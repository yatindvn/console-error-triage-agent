"""
Classification helpers for the console error triage agent.

Pure functions: no browser, no network. Used by console_triage.py and testable
on their own. In the Kiro/agent version the AI can refine severity and add a
likely-cause note; these rules are the deterministic baseline.
"""
import re

SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}
STATUS_ORDER = {"New on prod": 0, "Prod": 1, "Both": 2, "Only on dev": 3, "Dev": 4}


def normalize_signature(text, location=""):
    """Collapse a console/network message to a stable signature so the same
    error on dev and prod matches, ignoring volatile bits (ids, line:col, query)."""
    s = (text or "").strip()
    s = re.sub(r"https?://[^\s)'\"]+", "<url>", s)          # drop full URLs
    s = re.sub(r"\b[0-9a-f]{8,}\b", "<hash>", s, flags=re.I)  # hashes/ids
    s = re.sub(r"\b\d+\b", "<n>", s)                         # numbers, line:col
    s = re.sub(r"\s+", " ", s).strip()
    loc = re.sub(r"\?.*$", "", location or "")
    loc = re.sub(r":\d+(:\d+)?$", "", loc)
    return (s[:160] + (" @" + loc.rsplit("/", 1)[-1] if loc else "")).strip()


def severity(entry):
    """entry: dict with 'kind' ('console'|'pageerror'|'network'), 'type' and 'status'."""
    kind = entry.get("kind")
    if kind == "pageerror":
        return "High"
    if kind == "console":
        t = (entry.get("type") or "").lower()
        if t == "error":
            return "High"
        if t == "warning":
            return "Low"
        return "Low"
    if kind == "network":
        st = entry.get("status") or 0
        if st >= 500 or st == 0:        # server error or request failed/blocked
            return "High"
        if st == 404:
            return "Medium"
        if st >= 400:
            return "Medium"
    return "Low"


TRACKING_HOSTS = [
    "googletagmanager.com", "google-analytics", "google.com/ccm", "google.com/rmkt",
    "google.com/pagead", "doubleclick", "px.ads.linkedin.com", "clarity.ms",
    "facebook.net", "connect.facebook", "bat.bing.com", "hotjar", "/collect",
]


def explain(example, kind, status=None):
    """Plain-English description + likely cause for one finding."""
    t = example or ""
    low = t.lower()
    if any(h in low for h in TRACKING_HOSTS):
        return ("Third-party analytics/ads request that didn't complete. Usually caused by "
                "tracking protection, an ad blocker or consent settings, not a site bug. "
                "Safe to ignore unless this metric must be collected.")
    if "content security policy" in low:
        return ("The page's Content Security Policy blocked this connection. Expected when a "
                "host isn't allow-listed. Fix by adding the host to the CSP, or drop the call "
                "if it isn't needed.")
    if "mixed content" in low:
        return ("An HTTPS page tried to load an insecure http:// resource; the browser blocks "
                "it. Change the resource URL to https.")
    if kind == "network":
        if status == 404 or t.startswith("404"):
            return ("Resource not found (404). A file or endpoint is missing or the path is "
                    "wrong — check the deploy or the URL.")
        if status == 403 or t.startswith("403"):
            return ("Forbidden (403). The server refused access — an auth, permission or "
                    "hotlink-protection issue.")
        if (status or 0) >= 500 or t.startswith("5"):
            return ("Server error (5xx). The backend did not respond correctly — a server-side "
                    "problem to investigate.")
        if "request failed" in low:
            if ".js" in low:
                return ("A JavaScript file failed to load. If it's one of our own scripts, parts "
                        "of the page may break — check the path/CDN and the deploy.")
            return ("A network request failed outright (blocked, CORS, DNS or offline). Check "
                    "whether it's our resource or a third party.")
    if "is not defined" in low:
        return ("ReferenceError: the code used a function or variable that wasn't available. "
                "Often a script that failed to load, or loads in the wrong order.")
    if "not found" in low:
        return ("The script expected a page element that isn't present — likely a mismatch "
                "between the markup and the JavaScript (element renamed, removed or not "
                "rendered yet).")
    if "cannot read propert" in low or "is null" in low or "undefined" in low:
        return ("TypeError: the code tried to use something that was null/undefined — usually a "
                "missing element or data that hadn't loaded yet. Add a null-check/guard.")
    if "deprecat" in low:
        return "Deprecation warning. It still works today but the API is on the way out; plan to update it."
    if kind == "pageerror":
        return "An uncaught JavaScript error. It can stop later code on the page from running — worth investigating."
    return "A console message logged by the page or a script. Review whether it affects functionality."


def status_label(envs):
    """envs: set of environments the signature appeared in."""
    if envs == {"prod"}:
        return "New on prod"
    if envs == {"dev"}:
        return "Only on dev"
    return "Both"


def sort_key(row):
    return (STATUS_ORDER.get(row["Status"], 9),
            SEVERITY_ORDER.get(row["Severity"], 9),
            row["Page"])
