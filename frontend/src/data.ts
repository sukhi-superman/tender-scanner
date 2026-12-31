export type Status = "active" | "expiring" | "closed";

export interface Tender {
  bid_number: string;
  url: string;
  title: string;
  description: string;
  department: string;
  ministry: string;
  quantity: number | null;
  parent_bid_number: string | null;
  bid_start_date: string | null;
  bid_end_date: string | null;
  status: Status;
  gem_stage: string | null;
  matched_keywords: string[];
  matched_in: string[];
  relevance: "likely" | "review";
  match_snippet: string;
  first_seen_at: string;
  last_seen_at: string;
  first_seen_run: string | null;
}

export interface Search {
  query: string;
  scope: "open" | "closed";
  reported: number | null;
  parsed: number;
  complete: boolean;
}

export interface Run {
  run_id: string;
  started_at: string;
  finished_at: string | null;
  mode: "live" | "fixture" | "snapshot";
  status: "ok" | "partial" | "blocked" | "failed" | "running";
  error: string | null;
  matches_found: number;
  new_tenders: number;
  coverage_report: {
    pages_scraped: number;
    active_bids_reported: number | null;
    active_bids_parsed: number;
    closed_bids_parsed: number;
    lookback_days: number;
    cutoff_date: string | null;
    within_cutoff_count: number;
    lookback_from: string | null;
    lookback_complete: boolean | null;
    blocked: boolean;
    captcha: boolean;
    block_reason: string | null;
    dom_fallback_pages: number;
    pdfs_scanned: number;
    pdfs_failed: number;
    searches: Search[];
    searches_complete: boolean;
    notes: string[];
  };
}

export interface Keyword {
  key: string;
  label: string;
}

const IST = "Asia/Kolkata";
export const DAY = 86_400_000;

const fmt = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-IN", { timeZone: IST, ...o });
const dayFmt = fmt({ day: "numeric", month: "short" });
const dateFmt = fmt({ day: "numeric", month: "short", year: "numeric" });
const timeFmt = fmt({ hour: "numeric", minute: "2-digit", hour12: true });

export const shortDay = (ms: number) => dayFmt.format(ms);
export const day = (s: string | null) => (s ? dateFmt.format(new Date(s)) : "Not stated");
export const clock = (s: string | null) => (s ? timeFmt.format(new Date(s)).toUpperCase() : "");
export const stamp = (s: string | null) => (s ? `${day(s)}, ${clock(s)} IST` : "Not stated");

/** Worked out when the page opens: the stored value goes stale between scans. */
export function liveStatus(t: Tender, now: number, expiringDays = 3): Status {
  if (t.gem_stage === "Bid cancelled") return "closed";
  if (!t.bid_end_date) return t.status;
  const left = new Date(t.bid_end_date).getTime() - now;
  return left <= 0 ? "closed" : left <= expiringDays * DAY ? "expiring" : "active";
}

export function timeLeft(end: string | null, now: number): string {
  if (!end) return "";
  const h = (new Date(end).getTime() - now) / 3_600_000;
  if (h <= 0) return "Closed";
  if (h < 1) return "Under 1 hour left";
  if (h < 48) return `${Math.floor(h)} ${Math.floor(h) === 1 ? "hour" : "hours"} left`;
  return `${Math.floor(h / 24)} days left`;
}

/** Next 11:00 AM or 7:00 PM IST, the workflow's two start times. */
export function nextScan(now: number): string {
  const slots = [5.5, 13.5]; // hours UTC
  const midnight = Math.floor(now / DAY) * DAY;
  const next = [0, 1].flatMap((d) => slots.map((h) => midnight + d * DAY + h * 3_600_000)).find((t) => t > now)!;
  return new Date(next).toISOString();
}

export interface Filters {
  text: string;
  status: "" | "open" | Status;
  department: string;
  keywords: string[];
  onlyNew: boolean;
  hideReview: boolean;
}

export const buyer = (t: Tender) => t.ministry || t.department || "Not stated";

export function applyFilters(all: Tender[], f: Filters, now: number, lastRun?: string): Tender[] {
  const words = f.text.toLowerCase().split(/\s+/).filter(Boolean);
  return all.filter((t) => {
    const st = liveStatus(t, now);
    if (f.status === "open" ? st === "closed" : f.status && st !== f.status) return false;
    if (f.department && buyer(t) !== f.department) return false;
    if (f.keywords.length && !f.keywords.some((k) => t.matched_keywords.includes(k))) return false;
    if (f.onlyNew && t.first_seen_run !== lastRun) return false;
    if (f.hideReview && t.relevance === "review") return false;
    const hay = `${t.bid_number} ${t.parent_bid_number ?? ""} ${t.title} ${t.description} ${t.ministry} ${t.department}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  });
}

/** Security matches first, then open before closed, then the nearest deadline. */
export function order(a: Tender, b: Tender, now: number): number {
  const closed = (t: Tender) => Number(liveStatus(t, now) === "closed");
  const end = (t: Tender) => (t.bid_end_date ? new Date(t.bid_end_date).getTime() : Infinity);
  return (
    closed(a) - closed(b) ||
    Number(a.relevance === "review") - Number(b.relevance === "review") ||
    (closed(a) ? end(b) - end(a) : end(a) - end(b))
  );
}

export function toCsv(rows: Tender[], now: number): string {
  const cols: [string, (t: Tender) => string][] = [
    ["Bid number", (t) => t.bid_number],
    ["Title", (t) => t.title],
    ["Status", (t) => liveStatus(t, now)],
    ["Matched keywords", (t) => t.matched_keywords.join("; ")],
    ["Matched in", (t) => t.matched_in.join("; ")],
    ["Relevance", (t) => t.relevance],
    ["Ministry", (t) => t.ministry],
    ["Department", (t) => t.department],
    ["Bid start (IST)", (t) => t.bid_start_date ?? ""],
    ["Bid end (IST)", (t) => t.bid_end_date ?? ""],
    ["GeM stage", (t) => t.gem_stage ?? ""],
    ["Link", (t) => t.url],
    ["First seen (IST)", (t) => t.first_seen_at],
  ];
  const cell = (v: string) => {
    // A buyer-written title starting with = + - @ would run as a formula in Excel
    const safe = /^[=+\-@\t\r]/.test(v) ? `'${v}` : v;
    return `"${safe.replace(/"/g, '""')}"`;
  };
  return "\uFEFF" + [cols.map(([h]) => cell(h)), ...rows.map((t) => cols.map(([, f]) => cell(f(t))))].map((r) => r.join(",")).join("\r\n");
}
