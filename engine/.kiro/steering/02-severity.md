# Steering: Severity and what to flag

Assign severity to each finding:

- **High**
  - Uncaught JavaScript errors (page errors) — they can break functionality.
  - Console errors (`console.error`, thrown errors).
  - Network responses with status **5xx**, or requests that **failed** outright.
- **Medium**
  - Network **4xx** (404 missing asset/endpoint, 403 forbidden).
- **Low**
  - Console **warnings** (deprecations, mixed-content warnings).

Priority order in the report:
1. **New on prod + High** — regressions that reached production. These lead the report.
2. New on prod (any severity).
3. Both, then Only on dev.

When the AI adds value (the agent version), for each High finding add a one-line
**likely cause** in plain words (e.g. "missing null check on the menu element",
"analytics script 404 — wrong path after deploy"). Keep it a hypothesis, not a fix.

Do not report:
- Third-party noise the team has marked as known (keep an ignore-list of signatures).
- The same resource twice — one network finding per failing URL.
