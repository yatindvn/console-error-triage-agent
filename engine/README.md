# Console error triage agent — engine

The real tool. Opens each page on dev and prod, collects console/network errors,
compares the two, classifies severity, and writes an interactive HTML report + CSV.

Two ways to use it:
- **Web page** (`web_app.py`): type a URL, click Check, and the issues show up underneath.
- **Command line** (`console_triage.py`): checks a whole list of pages from a config file
  and writes `report.html` + `report.csv`.

## Contents
```
web_app.py          web page: enter a URL -> issues listed underneath
console_triage.py   main CLI: collect (browser) -> compare -> report
classify.py         severity + signature rules (pure, testable)
config.json         tothenew.com dev/prod URL pairs (11 pages)
sample_config.json  example dev/prod URL pairs
test_local_config.json  points at demo/sample_pages on a local server
ignore_list.json    patterns to hide (third-party trackers, etc.) — edit freely
requirements.txt    Python deps (playwright)
.kiro/              steering + prompts for the Kiro agent version
```

## Setup (one time)
```
pip install -r requirements.txt
python -m playwright install chromium
```
If `python` / `pip` aren't recognised on Windows, use `py` and `py -m pip` instead.

## Option 1 — Web page (quickest for any website)
```
python web_app.py
```
Then open **http://localhost:8000** in your browser. Press Ctrl+C in the terminal to stop.
Use `python web_app.py --port 9000` if port 8000 is busy.

- **Page URL** — paste any full URL (`http://` or `https://`) and click **Check**. The page is
  opened in a headless browser and its console errors, JS exceptions and failed network
  requests (4xx/5xx) are listed below with a severity and a "What this means" note.
- **More options → Compare with** — optional second URL, e.g. the dev/staging version of the
  same page. You then get the New on prod / Both / Only on dev comparison.
- **Hide third-party tracker/ad noise** — applies `ignore_list.json` (on by default).
- Filter the results by Status / Severity, and click **Download CSV** to save them.

It checks one page per click. To check many pages at once, use the command line below.

## Option 2 — Command line (many pages from a config)
```
# full run against dev/prod URLs in a config:
python console_triage.py config.json --out report

# save the raw captured data as well:
python console_triage.py config.json --out report --save-collected collected.json

# re-run triage/report from captured data, no browser:
python console_triage.py --from-json collected.json --out report
```
Open `report/report.html` (interactive: filter by status/severity, **Download CSV**), or use
`report/report.csv`.

### Testing another website
Make a new config (copy `sample_config.json`, e.g. to `mysite_config.json`) with that site's
pages, and give it its own output folder so the tothenew report isn't overwritten:
```
python console_triage.py mysite_config.json --out report_mysite
```
If the site has no dev/staging copy, give only `"prod"` for each page (prod-only run, no
comparison). Giving only `"dev"` works the same way.

### Quick local test (no real site)
```
# terminal 1 — serve the sample pages that throw errors on purpose
cd ..\demo
python -m http.server 8077 --directory sample_pages

# terminal 2 — from the engine folder
python console_triage.py test_local_config.json --out report
```
(Or start `web_app.py` and check `http://localhost:8077/home_prod.html`.)

### Options
| Flag | What it does |
|---|---|
| `--out DIR` | output folder (default `report`) |
| `--save-collected FILE` | also save the raw captured errors as JSON |
| `--from-json FILE` | rebuild the report from saved JSON, no browser |
| `--ignore FILE` | use a different ignore-list |
| `--no-ignore` | show everything, including third-party noise |
| `--fail-on-new-high` | exit code 1 if a High error is on prod but not dev (CI gate) |

## config.json
```json
{ "pages": [
  {"name": "Home", "dev": "https://dev.example.com/", "prod": "https://www.example.com/"}
] }
```
`name` is just the label shown in the report. `dev` or `prod` can be left out.

### Ignore-list
`ignore_list.json` holds substrings (hosts/text) to hide — third-party analytics and ads
are pre-filled, so that noise is filtered out by default and the report shows genuine site
errors. Edit the file to add or remove patterns. Use a different file with
`--ignore path\to\list.json`, or turn filtering off with `--no-ignore` (or untick the box in
the web page). The report notes how many findings were hidden.

## Limitations
- Pages are opened in a fresh, signed-out browser — pages behind a login or HTTP basic auth
  only show the login page's errors.
- Each page waits up to ~30 s to load, so long page lists take a while.

## How the 2 skills map
- **MCP** — in the Kiro/agent version the browser is driven through a browser MCP
  (Playwright MCP). This script uses Playwright directly as the same engine.
- **AI Agent** — the agent runs the multi-step loop (open → collect → compare → classify →
  summarise) across many pages and adds a likely-cause note per High finding.

## Run it automatically (CI)
`.github/workflows/console-triage.yml` (at the project root) runs the agent on a weekly
schedule and on demand, and **fails the run if a new High-severity error is on prod but not
dev** — a release-regression gate. The report is uploaded as a build artifact each time.
`--fail-on-new-high` is the flag that drives the gate; use it in any pipeline.

## Data handling
Only the pages you list (or type into the web page) are opened. Nothing else leaves the
machine. Point it at dev/stage and prod of your own site. Check with your mentor before
pointing it at any client URL.
