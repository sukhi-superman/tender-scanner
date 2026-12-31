# Tender Scanner

Checks India's Government e-Marketplace (GeM) twice a day for tenders that mention SBOM, CBOM, AIBOM, QBOM, HBOM,
supply chain, PQC or quantum readiness. It lists them on a dashboard and marks the new ones.

```
GitHub Actions, 11 AM and 7 PM IST
  └─ scanner (Python, Playwright) ── reads ──> bidplus.gem.gov.in
       ├─ data/*.json, or Supabase/Postgres
       └─ dashboard (React) on GitHub Pages, or api/ (FastAPI)
```

## Set up

1. **Create an empty GitHub repository** called `tender-scanner` and push this folder to it. Use a private one unless
   you are happy for others to see which tenders you track.

   ```bash
   git init -b main && git add . && git commit -m "Tender Scanner"
   git remote add origin https://github.com/YOUR-ORG/tender-scanner.git
   git push -u origin main
   ```

2. **Allow the workflow to save results.** Settings > Actions > General > Workflow permissions > *Read and write*.
3. **Add secrets, all optional.** Settings > Secrets and variables > Actions > *Secrets*:

   | Secret | Needed | Value |
   |---|---|---|
   | `DATABASE_URL` | optional | Supabase *session pooler* string. Without it, results are files in `data/` |
   | `PROXY_URL`, `PROXY_USERNAME`, `PROXY_PASSWORD` | optional | See "If GeM blocks the scanner" |

4. **Add variables** on the *Variables* tab, all optional: `MAX_PAGES`,
   `SCAN_PDF_SPECS`, `LOOKBACK_MODE`, `USER_AGENTS`, `SCANNER_RUNNER`. `.env.example` explains the ones the scanner reads.
5. **Test it.** Actions > *GeM scanner* > *Run workflow*, tick `dry_run`. The log and any page snapshots
   are attached to the run. Then run it again without `dry_run`.
6. **Turn on the dashboard.** Settings > Pages > Source: *GitHub Actions*. Every scan then publishes it.

   > A GitHub Pages site on a personal account is public. To keep the dashboard internal, delete the `dashboard` job from
   > `gem-scanner.yml` and run the FastAPI server on your own network.

`data/` starts with 35 matches collected from GeM on 31 December 2026. The first
real scan adds to them.

## Run it on your computer

```bash
python -m venv .venv && . .venv/bin/activate      # Python 3.11 or newer
pip install -e ".[dev]" && playwright install chromium
cp .env.example .env

SCRAPE_MODE=fixture DATA_DIR=/tmp/demo python -m scanner   # saved pages, no network
python -m scanner --dry-run --max-pages 2                  # real GeM, saves and sends nothing
pytest

cd frontend && npm install && npm run dev                  # dashboard
```

The all-in-one server, after `npm run build` in `frontend/`: `uvicorn api.main:app`. It has no sign-in, so do not put
it on the open internet. It reads the JSON files a scan writes, whichever store is in use.

## What a scan covers

1. **Every keyword, across all open bids**, through GeM's own search, read to the last page.
2. **The newest `MAX_PAGES` pages** of open bids (600 bids by default).
3. **Closed bids from the last 90 days.** The first complete pass reads the full window. Later scans re-read from three
   days before the last complete pass. Set `LOOKBACK_MODE=full` to read it all each time.
4. **Bid documents, only with `SCAN_PDF_SPECS=true`**: up to 40 open bids a run whose title is generic, plus the buyer
   terms and specification files they link to.

Each run saves a `coverage_report` and the dashboard shows it. What it cannot see:

- A keyword that is only inside a bid document, unless document reading is on. Even then, only documents of bids that
  the steps above came across are read.
- Bids GeM has withdrawn or hidden. GeM decides what stays visible after closing.
- Scanned documents with no text layer.

**"Probably not security work"** marks matches such as BHEL part drawings ("AS PER CBOM 0116…"). They stay in the list,
after the others. The rules are in `scanner/keywords.yml`.

## If GeM blocks the scanner

GeM sits behind a firewall that checks browsers, and may refuse data-centre addresses such as GitHub's. When it shows a
CAPTCHA or refuses a visit, the scanner **stops at once**. It keeps what it has, saves the page, marks the run *Blocked*
on the dashboard and fails the workflow so GitHub notifies you. It does not solve CAPTCHAs or hide
that it is automated. Each run sends Indian language and time-zone settings and one of four common screen sizes. The
browser name is left as it is unless you set `USER_AGENTS`.

Try these in order:

1. **Wait for the next run.** Short blocks clear by themselves.
2. **Slow down.** Lower `MAX_PAGES`. In the workflow's `env`, raise `MIN_DELAY_SECONDS` and `MAX_DELAY_SECONDS`.
3. **Use your own machine in India.** Settings > Actions > Runners > *New self-hosted runner*, label it `india`, and set the
   variable `SCANNER_RUNNER` to `["self-hosted","india"]`. It needs Python 3.12 and, on Linux, one run of
   `sudo playwright install-deps chromium`. This is the most dependable option. Use it only with a **private**
   repository: on a public one, strangers' pull requests could run code on your machine.
4. **Use one fixed proxy** you are entitled to use, through `PROXY_URL`. Do not rotate addresses to get round a refusal.
5. **Ask GeM.** Request API access or permission through its support channels, or use a licensed tender-data provider.
   A different source only has to offer `fetch()` and `pdf_text()`, like `FixtureGem` in `scanner/gem/sources.py`.

## GeM's terms and rate limits

Checked on 31 December 2026. This is not legal advice; have someone confirm it for your company.

- `bidplus.gem.gov.in/robots.txt` allows the listing and bid document pages. It disallows `/resources/` and three
  bank-guarantee paths. The scanner requests neither directly; the listing page loads its own styles and images from
  `/resources/`, as in any browser.
- GeM's [website policies](https://gem.gov.in/websitePolicies) forbid disrupting the service, getting round its security,
  and tracing information about other users. GeM publishes no request limit that we found.
- So the scanner reads one page at a time, waits 2 to 4.5 seconds between requests, backs off on errors, stops when
  refused, uses no login, and drops the buyer login names that GeM includes in its replies.

## Good to know about GitHub schedules

- They can start late when GitHub is busy, and only run from the default branch.
- In a public repository GitHub turns them off after 60 days without activity. The dashboard warns when no scan has
  run for over a day.

## Where things are

| Path | What it does |
|---|---|
| `scanner/keywords.yml` | Keywords and look-alike rules |
| `scanner/gem/portal.yml` | Everything tied to GeM's page. See [docs/SELECTORS.md](docs/SELECTORS.md) |
| `scanner/gem/sources.py` | Browser client and fixture replay |
| `scanner/pipeline.py` | One scan from start to finish |
| `supabase/schema.sql` | Tables, created automatically on first run |
| `frontend/`, `api/` | Dashboard and optional server |
| `.github/workflows/gem-scanner.yml` | The schedule |
