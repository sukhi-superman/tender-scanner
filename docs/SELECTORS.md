# Updating the GeM selectors

Everything that depends on how GeM's site is built is in **`scanner/gem/portal.yml`**. The rest of the
scanner works on clean records and does not need to change.

## How a page is read

1. Playwright opens `/all-bids` and waits for bid cards.
2. It sets the page's own `window.param` and `window.filter`, then calls the page's own `loadBids(page)`.
   The site sends its normal request, with its own cookie and token.
3. The scanner catches the reply to `POST /all-bids-data` and reads the JSON.
4. If the JSON is not in the expected shape, it reads the cards on the page instead.
   The run record counts these as `dom_fallback_pages`.
5. If `loadBids` is gone, it types into the search box and clicks Next. This reaches open bids only.

The request GeM's page sends:

```json
{"page": 1,
 "param":  {"searchBid": "SBOM", "searchType": "fullText"},
 "filter": {"bidStatusType": "ongoing_bids", "byType": "all", "highBidValue": "",
            "byEndDate": {"from": "", "to": ""}, "sort": "Bid-Start-Date-Latest"}}
```

## Which setting to change

| What you see | Change in `portal.yml` | How to find the new value |
|---|---|---|
| Log says "JSON not usable (reply has no record list…)" | `json.docs`, `json.total` | DevTools > Network > `all-bids-data` > Response |
| Log says "no record had a usable bid number" | `fields` | Same reply. Add the new name first in the list and keep the old one after it |
| "could not read page…" with a timeout | `data_path`, `page_function` | DevTools > Network, then search the page source for that address |
| Titles or departments empty in fallback mode | `dom.*` | Right-click a card > Inspect |
| "could not open the bid listing", but the page looks normal in the saved screenshot | `dom.ready` | The element that holds the first bid card |
| A real block is reported as a timeout | `block.captcha`, `block.refused` | Copy a phrase from the saved `.html` file |
| Links open the wrong document | `document_paths` | `loadBids` in the page source builds them |

Then check:

```bash
pytest tests/test_parse.py tests/test_live_client.py
python -m scanner --dry-run --max-pages 1       # reads GeM, saves and sends nothing
```

If GeM changed the JSON, save a reply over the matching file in `tests/fixtures/gem/` so the tests cover the
new shape. Remove the `b.b_created_by` field first: it holds buyer login names.

## GeM behaviour worth knowing

Checked on the live site on 31 December 2026.

- **Times are mislabelled.** `2027-01-07T17:00:00Z` means 5:00 PM in India, not UTC. GeM's page prints it that way too.
- **An empty search answers HTTP 404** with "No data found". It is not an error.
- **Search matches any word.** "supply chain" returned 2,219 open bids, nearly all for "supply". The scanner
  searches "chain" (221) and checks the phrase itself. Set this with `portal_query` in `keywords.yml`.
- **Quotes break search.** `"supply chain"` in quotes returned all 45,143 open bids. "Exact" search found nothing for
  any keyword tried.
- **`b_category_name` is cut at about 100 characters.** `bd_category_name` has the full item list. Keywords are often only there.
- **Ten bids a page.** All open bids would take about 4,500 requests a run, which is why the scanner searches by keyword.
- **Closed bids** are under `bidStatusType: bidrastatus` and can be filtered by end date.

## Changing keywords

Edit `scanner/keywords.yml`. `noise` lists nearby words that mean the letters stand for something else. On GeM,
"CBOM" is usually BHEL's component drawing list and "PQC" is often a purchase condition. Those matches are kept, marked
`review`, and listed last.
