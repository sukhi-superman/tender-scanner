import { useEffect, useMemo, useState } from "react";
import { ScanRecord } from "./ScanRecord";
import { TenderTable } from "./TenderTable";
import {
  type Filters, type Keyword, type Run, type Tender,
  applyFilters, buyer, clock, day, liveStatus, nextScan, order, stamp, toCsv,
} from "./data";

const NO_FILTERS: Filters = { text: "", status: "", department: "", keywords: [], onlyNew: false, hideReview: false };

async function load<T>(file: string): Promise<T | null> {
  const r = await fetch(`./data/${file}`, { cache: "no-cache" });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

export function App() {
  const [tenders, setTenders] = useState<Tender[] | null>(null);
  const [keywords, setKeywords] = useState<Keyword[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [failed, setFailed] = useState(false);
  const [f, setF] = useState<Filters>(NO_FILTERS);
  const [showFilters, setShowFilters] = useState(false); // phones only; wide screens always show them
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    Promise.all([
      load<{ keywords: Keyword[]; tenders: Tender[] }>("tenders.json"),
      load<{ runs: Run[] }>("runs.json"),
    ])
      .then(([t, r]) => {
        setTenders(t?.tenders ?? []);
        setKeywords(t?.keywords ?? []);
        setRuns(r?.runs ?? []);
      })
      .catch(() => setFailed(true));
    const id = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(id);
  }, []);

  const last = runs[0];
  const lastGood = runs.find((r) => r.status === "ok" || r.status === "partial");
  const all = tenders ?? [];
  const shown = useMemo(
    () => applyFilters(all, f, now, last?.run_id).sort((a, b) => order(a, b, now)),
    [all, f, now, last],
  );
  const set = (patch: Partial<Filters>) => setF((old) => ({ ...old, ...patch }));

  const open = all.filter((t) => liveStatus(t, now) !== "closed");
  const worth = open.filter((t) => t.relevance === "likely").length;
  const newCount = all.filter((t) => t.first_seen_run === last?.run_id).length;
  const review = all.filter((t) => t.relevance === "review").length;
  const departments = [...new Set(all.map(buyer))].sort();
  const active = [f.status, f.department, f.onlyNew, f.hideReview].filter(Boolean).length;
  const filtered = JSON.stringify(f) !== JSON.stringify(NO_FILTERS);

  function exportCsv() {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([toCsv(shown, now)], { type: "text/csv;charset=utf-8" }));
    a.download = `gem-tenders-${new Date(now).toISOString().slice(0, 10)}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  return (
    <>
      <header className="top">
        <div className="wrap top-row">
          <Brand />
          <h1>Tender Scanner</h1>
          <dl className="scan-times">
            <div>
              <dt>Last scan</dt>
              <dd>{last ? <>{day(last.finished_at ?? last.started_at)}, {clock(last.finished_at ?? last.started_at)} IST</> : "None yet"}</dd>
            </div>
            <div>
              <dt>Next scan</dt>
              <dd>{stamp(nextScan(now))}</dd>
            </div>
          </dl>
        </div>
      </header>

      <main className="wrap">
        {failed && (
          <p className="notice bad" role="alert">
            The tender data did not load. Reload the page. If it keeps failing, check that data/tenders.json was published.
          </p>
        )}
        <Health last={last} lastGood={lastGood} now={now} />

        {tenders && !failed && (
          <>
            <section aria-label="Summary" className="summary">
              <p className="lead">
                {worth} open {worth === 1 ? "tender" : "tenders"} worth reading
              </p>
              <ul className="counts">
                <li><b>{all.length}</b> total matches in the last {last?.coverage_report.lookback_days ?? 90} days</li>
                <li><b>{newCount}</b> new since last run</li>
                <li><b>{open.filter((t) => liveStatus(t, now) === "expiring").length}</b> closing within 3 days</li>
                <li><b>{review}</b> matched but probably not security work</li>
              </ul>
            </section>

            <h2 className="scope-h" id="kw-h">Keywords</h2>
            <div className="scope" role="group" aria-labelledby="kw-h">
              {keywords.map((k) => {
                const n = all.filter((t) => t.matched_keywords.includes(k.key)).length;
                const on = f.keywords.includes(k.key);
                return (
                  <button
                    key={k.key} type="button" aria-pressed={on} className={n ? "" : "none"}
                    onClick={() => set({ keywords: on ? f.keywords.filter((x) => x !== k.key) : [...f.keywords, k.key] })}
                  >
                    <strong>{k.key[0].toUpperCase() + k.key.slice(1)}</strong>
                    <span className="n">{n}</span>
                    {k.label.toLowerCase() !== k.key.toLowerCase() && <small>{k.label}</small>}
                  </button>
                );
              })}
            </div>

            <div className={showFilters ? "filters open" : "filters"}>
              <label className="grow">
                Search
                <input type="search" value={f.text} placeholder="Title, bid number or buyer" onChange={(e) => set({ text: e.target.value })} />
              </label>
              <button
                type="button" className="filter-toggle" aria-expanded={showFilters} onClick={() => setShowFilters(!showFilters)}
              >
                Filters{active > 0 && ` (${active})`}
              </button>
              <label className="extra">
                Status
                <select value={f.status} onChange={(e) => set({ status: e.target.value as Filters["status"] })}>
                  <option value="">All</option>
                  <option value="open">All open</option>
                  <option value="active">Active</option>
                  <option value="expiring">Closing within 3 days</option>
                  <option value="closed">Closed</option>
                </select>
              </label>
              <label className="extra">
                Department
                <select value={f.department} onChange={(e) => set({ department: e.target.value })}>
                  <option value="">All</option>
                  {departments.map((d) => <option key={d}>{d}</option>)}
                </select>
              </label>
              <label className="check extra">
                <input type="checkbox" checked={f.onlyNew} onChange={(e) => set({ onlyNew: e.target.checked })} />
                New since last run
              </label>
              <label className="check extra">
                <input type="checkbox" checked={f.hideReview} onChange={(e) => set({ hideReview: e.target.checked })} />
                Hide probable false matches
              </label>
              <button type="button" className="action" disabled={!shown.length} onClick={exportCsv}>Export CSV</button>
            </div>

            <p className="result-line" aria-live="polite">
              Showing {shown.length} of {all.length}
              {filtered && <button type="button" className="link" onClick={() => setF(NO_FILTERS)}>Clear filters</button>}
            </p>

            {shown.length ? (
              <TenderTable rows={shown} now={now} lastRun={last?.run_id} keywords={keywords} />
            ) : (
              <p className="empty">
                {all.length
                  ? "No tender fits these filters. Clear them to see all matches."
                  : "No matches yet. They appear here after the first scan finds one."}
              </p>
            )}
            {last && <ScanRecord runs={runs} />}
          </>
        )}
      </main>
    </>
  );
}

function Brand() {
  // The file is shown as supplied. Its white margin overlaps the white header; see .brand in style.css
  const [missing, setMissing] = useState(false);
  if (missing) return <span className="brand-name">IntelliXBOM</span>;
  return <img className="brand" src="./brand/logo.jpg" alt="IntelliXBOM" onError={() => setMissing(true)} />;
}

function Health({ last, lastGood, now }: { last?: Run; lastGood?: Run; now: number }) {
  if (!last) return null;
  const since = lastGood ? `Tenders below are from ${stamp(lastGood.finished_at)}.` : "";
  if (last.status === "blocked") {
    return (
      <p className="notice bad" role="alert">
        <strong>{last.coverage_report.captcha ? "GeM asked for a CAPTCHA and the scan stopped." : "GeM refused the scan."}</strong>{" "}
        New tenders may be missing. {since} See “If GeM blocks the scanner” in the README.
      </p>
    );
  }
  if (last.status === "failed") {
    return <p className="notice bad" role="alert"><strong>The last scan failed.</strong> New tenders may be missing. {since} The run log is in GitHub Actions.</p>;
  }
  if (now - new Date(last.started_at).getTime() > 26 * 3_600_000) {
    return <p className="notice warn"><strong>No scan in over a day.</strong> {since} Check that the schedule is still on in GitHub Actions.</p>;
  }
  if (last.mode === "snapshot") {
    return <p className="notice info">These tenders were collected by hand from GeM on {day(last.started_at)}. The first scheduled scan will replace this note.</p>;
  }
  if (last.mode === "fixture") return <p className="notice warn">This is test data, not a live scan.</p>;
  return null;
}
