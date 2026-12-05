# Console error triage agent — demo

For showing the team. No install.

## Contents
- `console_triage_demo.html` — open in a browser. A sample triage report (dummy site):
  filter by status (New on prod / Both / Only on dev) and severity, Copy CSV.
- `demo_collected.json` — the sample captured data behind the demo report.
- `sample_pages/` — small HTML pages that deliberately emit console/network errors, so you
  can show a **real** run end to end on a local server:

```
python -m http.server 8077 --directory sample_pages
# then, from the engine folder, point a config at http://localhost:8077/... and run console_triage.py
```

## What the demo shows
- 5 dummy pages, 9 findings across dev vs prod.
- The errors that matter — New-on-prod High (a `gtag` ReferenceError, a 500) at the top —
  separated from dev-only noise.

## How it relates to the real tool
Same report, same logic. In the live tool the agent drives a real browser (via a browser
MCP) over your actual pages and Kiro adds a likely-cause note. The demo uses captured
sample data so it runs anywhere with no setup and no real site.
