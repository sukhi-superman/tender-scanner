import { type Run, clock, day, stamp } from "./data";

type State = "pass" | "part" | "fail" | "skip";
const WORD: Record<State, string> = { pass: "Yes", part: "Partly", fail: "No", skip: "Not run" };
const RUN: Record<Run["status"], string> = { ok: "Complete", partial: "Partly complete", blocked: "Blocked", failed: "Failed", running: "Running" };
const num = (n: number | null) => (n == null ? "unknown" : n.toLocaleString("en-IN"));

export function ScanRecord({ runs }: { runs: Run[] }) {
  const r = runs[0];
  const c = r.coverage_report;
  const openSearches = c.searches.filter((s) => s.scope === "open");
  const doneSearches = openSearches.filter((s) => s.complete).length;

  const checks: [State, string, string][] = [
    [
      c.blocked || !c.pages_scraped ? "fail" : "pass",
      "GeM let the scanner in",
      c.blocked ? `${c.block_reason ?? "Refused"}${c.captcha ? " (CAPTCHA)" : ""}` : c.pages_scraped ? "No CAPTCHA or firewall block" : r.error ?? "No page was read",
    ],
    [
      c.searches_complete ? "pass" : doneSearches ? "part" : "fail",
      "Every keyword searched across open bids",
      `${doneSearches} of ${openSearches.length} searches finished. GeM lists ${num(c.active_bids_reported)} open bids. ${num(c.active_bids_parsed)} came up and were checked.`,
    ],
    [
      c.lookback_complete == null ? "skip" : c.lookback_complete ? "pass" : "part",
      `Closed bids checked back to ${c.lookback_from ? day(c.lookback_from) : day(c.cutoff_date)}`,
      `${num(c.closed_bids_parsed)} closed bids read. ${num(c.within_cutoff_count)} matches fall inside the ${c.lookback_days}-day window.`,
    ],
    [
      c.pdfs_scanned ? "pass" : "skip",
      "Bid documents read",
      c.pdfs_scanned || c.pdfs_failed ? `${c.pdfs_scanned} read, ${c.pdfs_failed} unreadable` : "Off. Only listing text was searched.",
    ],
  ];

  return (
    <section className="record" aria-labelledby="record-h">
      <h2 id="record-h">What the last scan covered</h2>
      <p>
        {RUN[r.status]}, {stamp(r.finished_at)}. {num(c.pages_scraped)} pages read.
      </p>
      <ul className="checks">
        {checks.map(([state, name, detail]) => (
          <li key={name} className={state}>
            <span className="state">{WORD[state]}</span>
            <strong>{name}</strong>
            <span>{detail}</span>
          </li>
        ))}
      </ul>
      {c.notes.length > 0 && <ul className="notes">{c.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      <p className="limits">
        <strong>About the {c.lookback_days}-day window.</strong> It holds bids that opened or closed since {day(c.cutoff_date)} and are still
        visible on GeM. A bid GeM has withdrawn or hidden cannot be found. Search looks at bid titles and item lists, so a
        keyword that appears only inside a bid document is missed unless document reading is on.
      </p>

      {runs.length > 1 && (
        <details>
          <summary>Earlier scans</summary>
          <table className="runs">
            <thead><tr><th>Scan</th><th>Result</th><th>Pages</th><th>New</th></tr></thead>
            <tbody>
              {runs.slice(1, 21).map((x) => (
                <tr key={x.run_id}>
                  <td>{day(x.started_at)}, {clock(x.started_at)}</td>
                  <td>{RUN[x.status]}</td>
                  <td>{x.coverage_report.pages_scraped ?? 0}</td>
                  <td>{x.new_tenders}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </section>
  );
}
