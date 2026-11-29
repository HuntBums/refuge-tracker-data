# Hunt Bums Refuge Tracker: data system

Powers https://huntbums.com/california-refuge-hunt-results/. A scheduled GitHub
Actions job checks CDFW's Waterfowl Hunt Results, ingests new and corrected
weekly reports, and publishes `data/dataset/public.json`, which the article reads.

## What is live and what is not
Nothing in this package is deployed on huntbums.com. Everything was tested here:
the ingester against CDFW's live site, and the plugin and Code Module inside a
real WordPress install (WordPress core from GitHub, on SQLite). Divi itself and
your host were not available to test. Until the pieces below are installed, the
tracker shows the results built into the Code Module (through November 22,
2026) and will not update by itself.

## Two ways the page gets new data
- **Without the plugin (simplest):** run `scripts/publish_to_github.sh` once from a
  machine signed in to GitHub. It creates a public repository, pushes this folder
  and starts the scheduled job. Every run commits `data/dataset/public.json`
  (data plus check status), and the tracker page reads it from
  raw.githubusercontent.com. Put the printed URL in `deploy.json`, rebuild the
  Code Module, paste it once. No WordPress access, plugin or password is needed.
- **With the plugin (recommended on top):** the page reads its own site first,
  and the plugin keeps the page's built-in data, no-JavaScript summary and
  structured data current for search engines, and runs the watchdog.

The page tries the site endpoint, then the public file, and uses whichever is
newer and well formed. It refuses data smaller than what it already shows.

## How updates work
1. **GitHub Actions** (`.github/workflows/refuge-tracker.yml`) runs three times a
   day, October through February. It can also be started by hand or by the
   WordPress watchdog.
2. It runs `ingest/hb_ingest.py`, which reads CDFW's Waterfowl page, finds new
   or corrected report PDFs (by document ID and file hash), saves every PDF in
   `data/archive/`, parses and validates the rows, drops duplicates, and
   rebuilds `data/records.csv` and `data/dataset/`. Downloads retry three times.
3. A report that fails validation is rejected. The verified dataset stays in
   place, the run is logged (`data/logs/ingest.log`, `data/history.jsonl`), the
   workflow fails and opens a GitHub issue.
4. The job posts the dataset to the `hb-refuge-tracker` WordPress plugin
   (retrying network errors). The plugin validates again, refuses anything that
   shrank by more than 10%, keeps the previous copy, clears page caches, and
   emails the site admin once per new failure.
5. On the tracker page, the plugin swaps the snapshot inside the Code Module for
   the stored verified data and the current no-JavaScript summary, and adds
   Dataset structured data with the current date. The page also fetches
   `/wp-json/huntbums/v1/refuge-tracker` as a backup; any failure there keeps
   what is on the page.
6. **WordPress watchdog** (WP-Cron, twice a day, in season): emails the admin if
   the GitHub job hasn't reported in 36 hours, if the newest hunt date is more
   than 12 days old, or if CDFW lists a report the tracker still doesn't have
   after a day. If `HBRT_GITHUB_REPO` and `HBRT_GITHUB_TOKEN` are defined in
   wp-config.php, it also asks GitHub to rerun the job.

Status fields kept separately: last CDFW check, last successful check, failures
in a row, last data update, latest hunt date, stale flag. The tracker shows the
data date and the check date, and warns when a check failed or data looks old.

## Install (needs your approval and credentials)
1. Create a private GitHub repository and upload this folder, including `.github/`.
2. WordPress: upload `wordpress/hb-refuge-tracker` as a plugin and activate it
   (one new plugin; try staging first if you have it).
3. WordPress: Users, your profile, Application Passwords: create one.
4. GitHub repository secrets: `HB_WP_ENDPOINT`
   (`https://huntbums.com/wp-json/huntbums/v1/refuge-tracker`), `HB_WP_USER`,
   `HB_WP_APP_PASSWORD`.
5. Actions, Refuge tracker, Run workflow. Then Tools, Refuge Tracker in
   WordPress should show the date, the check time and "Next watchdog run".
6. Paste `divi/refuge-tracker-code-module.html` into the page's Code Module.
7. Optional: in wp-config.php define `HBRT_GITHUB_REPO` (owner/name) and
   `HBRT_GITHUB_TOKEN` (fine-grained token with Actions read/write on that repo
   only) so the watchdog can restart a stalled job.
8. WP-Cron runs on page visits. If the host disables it, point a real server
   cron at `wp-cron.php` or the watchdog will not run.

## Manual recovery
- Rerun: `python3 ingest/hb_ingest.py run --data data`
- Push: `HB_WP_ENDPOINT=... HB_WP_USER=... HB_WP_APP_PASSWORD=... python3 ingest/hb_ingest.py push --data data`
- WordPress, Tools, Refuge Tracker: upload a tracker.json, restore the previous
  copy, or run the watchdog now.

## Rules the numbers follow
- Averages are total birds divided by total hunter visits. Daily averages are
  never averaged.
- Missing is never zero. The tracker separates: no birds taken, 0 hunters
  listed, no result posted, zone closed (2026-27 season dates), under 30
  hunters, and lines left out for exceeding the daily limit (one exists:
  Grizzly Island, Nov 12, 2022, 398 ducks from 16 hunters).
- Ranking needs 30 hunter visits in the week (`ranking_min_hunters`).
- "Vs. usual" compares the same area, same week, same shoot days in other
  seasons. Statewide and regional comparisons use only areas that reported in
  both seasons. Season-to-date comparisons use only shared areas.
- Trend (improving, steady, declining): last three reported weeks against the
  three before. Needs two reported weeks and 90 hunter visits in each window.
  Called a change only if it is at least 15% and more than two standard errors
  (ratio estimator over area-days). It describes the past.
- CDFW names each area's #1 and #2 bird per day and publishes no species counts.
  Species figures count area-days, never birds.

## Tests (results in `test-results/`)
- `tests/test_ingest.py`: 17 tests (new, repeated, corrected, duplicate,
  source down, invalid layouts, missing species, zero hunters, season change,
  status and stale tracking, log file, push retries, no retry on a refusal, public data file).
- `test-results/weekly-cycle-end-to-end.txt`: a full weekly cycle on the test
  WordPress site: site holds the prior week, watchdog flags the missing CDFW
  report, a live CDFW check ingests it, the push updates the page and endpoint,
  and the result matches the verified dataset.
- `tests/plugin_stub_test.php`: 13 plugin checks without WordPress.
- `tests/browser_qa.py`: 55 scripted browser checks, run in Chromium, WebKit
  (Safari's engine, iPhone 13 profile) and Android (Pixel 7 profile), and again
  against the plugin-served WordPress page. Scripted checks, not user research.
- `tests/wp_watchdog_check.php`: watchdog scenarios used on the test site.
- `test-results/cdfw-recheck.txt`: a separate parser re-added every 2026-27
  weekly PDF; totals match the dataset.
