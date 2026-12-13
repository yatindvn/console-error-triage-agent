# Console Error Triage Agent

C2 evaluation use case — **MCP + AI Agent**. An agent that checks web pages for console
and network errors across dev and prod, compares them, and triages what it finds.

Two versions:

## engine/ — the real tool
Runs with a browser (via a browser MCP in the Kiro agent version, or Playwright directly).
Opens dev + prod URLs, collects console/network errors, compares, classifies severity,
writes an interactive HTML report + CSV (with a Download CSV button). Contains the engine,
the `.kiro` agent config and helper files. See `engine/README.md`.

Quickest way to try it on any site — the web page:
```
cd engine
pip install -r requirements.txt
python -m playwright install chromium
python web_app.py
```
Open http://localhost:8000, paste a URL, click **Check** — the issues are listed underneath.
For many pages at once: `python console_triage.py config.json --out report`.

## demo/ — for showing the team
A zero-setup sample report you open in a browser, plus sample pages for a real local run.
See `demo/README.md`. Live version published as a Claude artifact (link in chat).

## Why this use case
- It automates a real QA release check that is done by hand today, so the time saving is
  easy and honest to measure.
- It is very visual in a demo — a prioritised list of what's broken, dev vs prod.
- It reads only your own site's pages; no client taxpayer data involved.

## The 2 skills
- **MCP** — the browser is driven through a browser MCP (Playwright MCP) so the AI can open
  pages and read the console/network, not just chat about them.
- **AI Agent** — it runs the full open → collect → compare → classify → summarise loop on
  its own across many pages, and adds a likely-cause note per High finding.

## Data handling
Point it at dev/stage and prod of your own site. Confirm with your mentor before pointing
it at any client URL. Nothing beyond the listed pages is opened.
