# Console error triage agent — engine

The real tool. Opens each page on dev and prod, collects console/network errors,
compares the two, classifies severity, and writes an interactive HTML report + CSV.

## Contents
```
console_triage.py   main CLI: collect (browser) -> compare -> report
classify.py         severity + signature rules (pure, testable)
sample_config.json  example dev/prod URL pairs
ignore_list.json    patterns to hide (third-party trackers, etc.) — edit freely
requirements.txt    Python deps (playwright)
.kiro/              steering + prompts for the Kiro agent version
```

## Setup
```
pip install -r requirements.txt
python -m playwright install chromium
```

## Run
```
# full run against dev/prod URLs in a config:
python console_triage.py config.json --out report

# save the raw captured data as well:
python console_triage.py config.json --out report --save-collected collected.json

# re-run triage/report from captured data, no browser:
python console_triage.py --from-json collected.json --out report
```
Open `report/report.html` (interactive: filter by status/severity, Copy CSV), or import
`report/report.csv`.

### Ignore-list
`ignore_list.json` holds substrings (hosts/text) to hide — third-party analytics and ads
are pre-filled, so that noise is filtered out by default and the report shows genuine site
errors. Edit the file to add or remove patterns. Use a different file with
`--ignore path\to\list.json`, or turn filtering off with `--no-ignore`. The report notes how
many findings were hidden.

## config.json
```json
{ "pages": [
  {"name": "Home", "dev": "https://dev.example.com/", "prod": "https://www.example.com/"}
] }
```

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
Only the pages you list are opened. Nothing else leaves the machine. Point it at dev/stage
and prod of your own site. Check with your mentor before pointing it at any client URL.
