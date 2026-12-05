# Steering: Console error triage agent

This project is an **agent that checks web pages for console and network errors across
environments (dev vs prod) and triages what it finds**. It is for QA release checks.

What the agent does, for each page in the config:
1. Open the **dev** URL and the **prod** URL in a browser.
2. Collect **console errors and warnings**, **uncaught page errors**, and **failed network
   requests** (HTTP 4xx/5xx and requests that failed outright).
3. Compare dev vs prod and label each unique error:
   - **New on prod** — present on prod, not on dev (the most important class).
   - **Only on dev** — present on dev, not on prod.
   - **Both** — present in both.
4. Assign a **severity** (see 02-severity) and write a report sorted so the most urgent
   findings are first.

Rules:
- Match the same error across dev and prod by a normalized signature (ignore ids,
  line:col, query strings), so one real error is one finding.
- Never invent errors. Only report what the browser actually logged.
- The browser is driven through a browser MCP (for example Playwright MCP); the Python
  engine (`console_triage.py`) does the collection, comparison and report.
