# Prompts for the console triage agent (Kiro)

The steering files are applied automatically. Use these prompts with a browser MCP
(e.g. Playwright MCP) connected to Kiro.

## 1. Run a triage pass
> Using the browser MCP, for each page in `config.json` open the dev and prod URLs,
> collect console errors/warnings, uncaught errors and failed network requests, then
> compare dev vs prod and produce a triage report following the steering files.
> Lead with New-on-prod High findings and add a one-line likely cause for each High.

## 2. Run the engine directly (no AI needed for collection)
On the command line:
`python console_triage.py config.json --out report`
Open `report/report.html`, or import `report/report.csv`.

## 3. Add a likely cause to an existing report
> For each High finding in `report/report.csv`, add a one-line likely cause in plain
> words. It is a hypothesis to investigate, not a fix.

## 4. Maintain an ignore-list
> Here are signatures we consider known third-party noise: <paste>. Exclude them from
> future reports.

### Notes
- Only your own site's pages are opened; no other data leaves the machine.
- Start with dev vs prod of 5–10 key pages, then widen the config.
