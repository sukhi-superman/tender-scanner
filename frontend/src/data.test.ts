import { expect, test } from "vitest";
import { type Tender, applyFilters, liveStatus, nextScan, order, stamp, toCsv } from "./data";

const now = Date.parse("2026-12-31T19:30:00+05:30");
const t = (p: Partial<Tender>): Tender => ({
  bid_number: "GEM/2026/B/1", url: "https://x", title: "SBOM tool", description: "", department: "D", ministry: "M",
  quantity: 1, parent_bid_number: null, bid_start_date: "2026-12-01T10:00:00+05:30", bid_end_date: "2027-01-20T10:00:00+05:30",
  status: "active", gem_stage: null, matched_keywords: ["SBOM"], matched_in: ["title"], relevance: "likely", match_snippet: "",
  first_seen_at: "", last_seen_at: "", first_seen_run: "r1", ...p,
});
const none = { text: "", status: "" as const, department: "", keywords: [], onlyNew: false, hideReview: false };

test("next scan follows the 11 AM and 7 PM IST schedule", () => {
  expect(stamp(nextScan(now))).toContain("11:00 AM IST");
  expect(stamp(nextScan(Date.parse("2026-12-31T11:01:00+05:30")))).toBe("31 Dec 2026, 7:00 PM IST");
});
test("status is current, not as stored", () => {
  expect(liveStatus(t({ bid_end_date: "2026-12-31T19:00:00+05:30" }), now)).toBe("closed");
  expect(liveStatus(t({ bid_end_date: "2027-01-02T19:00:00+05:30" }), now)).toBe("expiring");
  expect(liveStatus(t({ gem_stage: "Bid cancelled" }), now)).toBe("closed");
});
test("filters combine", () => {
  const rows = [t({}), t({ bid_number: "2", relevance: "review", matched_keywords: ["CBOM"], first_seen_run: "r0" })];
  expect(applyFilters(rows, { ...none, keywords: ["CBOM"] }, now, "r1")).toHaveLength(1);
  expect(applyFilters(rows, { ...none, onlyNew: true }, now, "r1")[0].bid_number).toBe("GEM/2026/B/1");
  expect(applyFilters(rows, { ...none, hideReview: true, text: "sbom m" }, now, "r1")).toHaveLength(1);
});
test("open security matches come first", () => {
  const rows = [t({ bid_number: "c", bid_end_date: "2026-12-01T00:00:00+05:30" }), t({ bid_number: "r", relevance: "review" }), t({ bid_number: "a" })];
  expect(rows.sort((a, b) => order(a, b, now)).map((x) => x.bid_number)).toEqual(["a", "r", "c"]);
});
test("CSV quotes text and defuses formulas", () => {
  const csv = toCsv([t({ title: '=HYPERLINK("x")' })], now);
  expect(csv).toContain(`"'=HYPERLINK(""x"")"`);
});
