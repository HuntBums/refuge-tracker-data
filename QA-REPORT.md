# Refuge Tracker QA report (Nov 28, 2026, final)

## Tested and passing
| Area | What was checked | Result |
|---|---|---|
| Ingestion | 17 unit tests: new, repeated, corrected and duplicate reports; CDFW down; five kinds of bad PDF; zero hunters; missing species; season change; status, staleness, logging; push retries, public data file | 17 of 17 |
| Live source | Ingester run against CDFW (latest 4:25 pm Nov 28): 12 reports found, none new after Nov 18-22 | no change, as expected |
| Full weekly cycle | Test site rolled back one week; watchdog flagged the missing CDFW report; live CDFW check ingested Nov 18-22 (97 rows); push updated the page and endpoint; records match the verified dataset; watchdog clear | pass (`test-results/weekly-cycle-end-to-end.txt`) |
| Workflow steps | Parser self-test, ingest and commit steps run in a scratch git repository | pass |
| Data fallback | Site endpoint missing: public file supplies newer data. Truncated data refused | pass |
| Reconciliation | Separate parser re-added all eight 2026-27 weekly PDFs | hunters, ducks, geese match every week |
| WordPress plugin, real install | Activation schedules watchdog; GET 404 before data; POST without login 401; push stored; repeat push "unchanged"; 90% shrink refused (422); failing status emails once; recovery logged; GET returns data with 5-minute cache header | all pass |
| Watchdog, real install | Live CDFW page: no issues. Report missing for a day: flagged. Old data and silent GitHub job: flagged and emailed. Old seasons outside the tracker ignored (bug found and fixed) | all pass |
| Page in WordPress | Module in a page; plugin replaces embedded data and fallback summary; Dataset structured data present; page fetches the endpoint (HTTP 200) | pass |
| Browser QA | 55 checks: every tab, region, metric, sort, filter, favorite, returning summary, compare, history week and season, heat grid, species, Plan Ahead, keyboard tabs, deep links, no-JavaScript fallback; endpoint error, newer data, failed check, stale data, malformed response | 55 of 55 in Chromium, WebKit (iPhone 13), Android (Pixel 7); 55 of 55 on the WordPress page in Chromium and WebKit |
| Layout | 375, 390, 430, 768, 1280 px, all five views | no sideways overflow, no script errors |
| Reservation facts | 17-day deadline, $1.34 per hunt choice, results at least 7 days before the hunt | checked against wildlife.ca.gov today |

## Bird photos
All 21 species in the data have a photo: 20 from iNaturalist under CC BY (credit and link listed on the page under Bird photo credits) and one U.S. Fish and Wildlife Service public-domain photo. Each was checked by eye for species and, for ducks, an adult drake.

## Not verified
- Divi, your theme and your host. The Code Module was tested in a standard WordPress page, not inside Divi.
- GitHub Actions running in a real repository (no GitHub account is linked to this workspace), and WP-Cron on your host.
- Real iPhone and Android hardware. WebKit and the Pixel profile are close, not identical.

