import { useMemo, useState } from "react";
import { DAY, type Keyword, type Tender, clock, day, liveStatus, shortDay, timeLeft } from "./data";

const STATUS = { active: "Active", expiring: "Closing soon", closed: "Closed" };
const PLACES: Record<string, string> = {
  title: "title", description: "item list", department: "department", pdf_spec: "bid document",
};
const PAGE = 40;

export function TenderTable({ rows, now, lastRun, keywords }: { rows: Tender[]; now: number; lastRun?: string; keywords: Keyword[] }) {
  const [limit, setLimit] = useState(PAGE);
  // One shared axis for every row: 90 days back, and forward to the last closing date (30 to 60 days)
  const axis = useMemo(() => {
    const ends = rows.map((t) => (t.bid_end_date ? new Date(t.bid_end_date).getTime() : 0));
    const ahead = Math.min(60 * DAY, Math.max(30 * DAY, Math.max(...ends) - now + 3 * DAY));
    return { from: now - 90 * DAY, to: now + ahead };
  }, [rows, now]);
  const at = (ms: number) => Math.min(100, Math.max(0, ((ms - axis.from) / (axis.to - axis.from)) * 100));

  return (
    <>
      <table className="tenders">
        <thead>
          <tr>
            <th scope="col">Tender</th>
            <th scope="col">Buyer</th>
            <th scope="col">Matched</th>
            <th scope="col" className="window-col">
              <span>Open for bids</span>
              <span className="axis" aria-hidden="true">
                <i style={{ left: 0 }}>{shortDay(axis.from)}</i>
                <i className="today" style={{ left: `${at(now)}%` }}>Today</i>
                <i className="end" style={{ right: 0 }}>{shortDay(axis.to)}</i>
              </span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, limit).map((t) => {
            const st = liveStatus(t, now);
            const a = t.bid_start_date ? at(new Date(t.bid_start_date).getTime()) : 0;
            const b = t.bid_end_date ? at(new Date(t.bid_end_date).getTime()) : 100;
            return (
              <tr key={t.bid_number} className={`is-${st}`}>
                <td>
                  <a href={t.url} target="_blank" rel="noopener noreferrer">{t.title}</a>
                  <p className="ids">
                    {t.first_seen_run === lastRun && <mark>New</mark>}
                    <span>{t.bid_number}</span>
                    {t.parent_bid_number && <span>from {t.parent_bid_number}</span>}
                  </p>
                </td>
                <td>
                  {t.ministry || t.department || "Not stated"}
                  {t.ministry && t.department && <small>{t.department}</small>}
                </td>
                <td>
                  <p className="kws">{t.matched_keywords.map((k) => <span key={k}>{k}</span>)}</p>
                  {t.relevance === "review" && <p className="review">Probably not security work</p>}
                  <small><Snippet text={t.match_snippet} keywords={keywords} /></small>
                  <small>In the {t.matched_in.map((m) => PLACES[m]).join(" and ")}</small>
                </td>
                <td>
                  <span className="track" aria-hidden="true">
                    <span className="bar" style={{ left: `${a}%`, width: `${Math.max(1.5, b - a)}%` }} />
                    <span className="today" style={{ left: `${at(now)}%` }} />
                  </span>
                  <p className="ends">
                    <strong>{st === "closed" ? STATUS.closed : timeLeft(t.bid_end_date, now)}</strong>
                    <span>{st === "closed" ? "Closed" : "Closes"} {day(t.bid_end_date)}, {clock(t.bid_end_date)}</span>
                  </p>
                  {st === "closed" && t.gem_stage && <small>{t.gem_stage}</small>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {rows.length > limit && (
        <button type="button" className="action more" onClick={() => setLimit(limit + PAGE)}>
          Show {Math.min(PAGE, rows.length - limit)} more
        </button>
      )}
    </>
  );
}

function Snippet({ text, keywords }: { text: string; keywords: Keyword[] }) {
  const rx = useMemo(
    () => new RegExp(`(?<![a-z0-9])(${keywords.map((k) => k.key.split(/\s+/).join("[\\s-]+")).join("|") || "$^"})(?=s?(?![a-z0-9]))`, "gi"),
    [keywords],
  );
  return <>{text.split(rx).map((part, i) => (i % 2 ? <b key={i}>{part}</b> : part))}</>;
}
