#!/usr/bin/env python3
"""
Console error triage agent.

Opens each page on dev and prod, collects console errors/warnings and failed
network requests, compares the two environments, classifies severity, and writes
an interactive HTML report + a CSV.

Usage:
    # full run (needs Playwright + browser):
    python console_triage.py config.json --out report

    # triage + report only, from already-collected JSON (no browser):
    python console_triage.py --from-json collected.json --out report

config.json:
    { "pages": [ {"name": "Home", "dev": "https://dev.example.com/",
                                   "prod": "https://www.example.com/"}, ... ] }

Only reads the pages you list; nothing else leaves the machine. In the Kiro/agent
version the browser is driven through a browser MCP and the AI adds a likely-cause
note; this script is the deterministic engine behind it.
"""
import sys, os, json, csv, argparse, html, datetime
from classify import normalize_signature, severity, status_label, sort_key, explain

CSV_COLUMNS = ["Page", "Status", "Severity", "Kind", "Signature", "Example",
               "What this means", "Dev", "Prod"]


# ---------- collection (browser) ----------
def collect_page(context, url, env):
    """Open one URL, return a list of error/warning entries."""
    entries = []
    page = context.new_page()

    def on_console(msg):
        if msg.type in ("error", "warning"):
            # "Failed to load resource" is the console echo of a network error we
            # already capture (with the status code) via on_response/on_requestfailed.
            if msg.text.startswith("Failed to load resource"):
                return
            loc = msg.location or {}
            entries.append({"kind": "console", "type": msg.type, "status": None,
                            "text": msg.text, "location": loc.get("url", ""), "env": env})

    def on_pageerror(exc):
        entries.append({"kind": "pageerror", "type": "error", "status": None,
                        "text": str(exc).splitlines()[0][:300], "location": "", "env": env})

    def on_response(resp):
        try:
            if resp.status >= 400:
                entries.append({"kind": "network", "type": "http", "status": resp.status,
                                "text": f"{resp.status} {resp.url}", "location": resp.url, "env": env})
        except Exception:
            pass

    def on_requestfailed(req):
        entries.append({"kind": "network", "type": "failed", "status": 0,
                        "text": f"request failed: {req.url}", "location": req.url, "env": env})

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("response", on_response)
    page.on("requestfailed", on_requestfailed)
    try:
        page.goto(url, wait_until="load", timeout=30000)
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        page.wait_for_timeout(600)
    except Exception as e:
        entries.append({"kind": "pageerror", "type": "error", "status": None,
                        "text": f"PAGE DID NOT LOAD: {str(e).splitlines()[0][:200]}",
                        "location": url, "env": env})
    page.close()
    return entries


def collect_all(config):
    from playwright.sync_api import sync_playwright
    collected = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context()
        for pg in config["pages"]:
            name = pg["name"]
            collected[name] = {}
            for env in ("dev", "prod"):
                if pg.get(env):
                    collected[name][env] = collect_page(context, pg[env], env)
        browser.close()
    return collected


# ---------- triage ----------
def _dedupe_network(entries):
    """Collapse duplicate network entries for the same resource in one env,
    keeping the one with a real HTTP status over a bare 'request failed'."""
    best = {}
    out = []
    for e in entries:
        if e.get("kind") != "network":
            out.append(e)
            continue
        key = (e.get("env"), (e.get("location") or "").split("?")[0])
        prev = best.get(key)
        if prev is None:
            best[key] = e
            out.append(e)
        elif (e.get("status") or 0) > (prev.get("status") or 0):
            prev.update(e)   # upgrade in place (keeps its position in out)
    return out


def triage(collected):
    rows = []
    for name, envs in collected.items():
        envs = {env: _dedupe_network(entries) for env, entries in envs.items()}
        configured = set(envs.keys())   # which environments were actually checked
        # signature -> {envs:set, kind, example, sev}
        sigs = {}
        for env, entries in envs.items():
            for e in entries:
                sig = normalize_signature(e["text"], e.get("location", ""))
                rec = sigs.setdefault(sig, {"envs": set(), "kind": e["kind"],
                                            "example": e["text"][:200], "sev": severity(e)})
                rec["envs"].add(env)
                # keep the most severe classification seen
                if severity(e) == "High":
                    rec["sev"] = "High"
        for sig, rec in sigs.items():
            if "dev" not in configured:        # prod-only run: nothing to compare against
                status = "Prod"
            elif "prod" not in configured:
                status = "Dev"
            else:
                status = status_label(rec["envs"])
            rows.append({
                "Page": name,
                "Status": status,
                "Severity": rec["sev"],
                "Kind": rec["kind"],
                "Signature": sig,
                "Example": rec["example"],
                "What this means": explain(rec["example"], rec["kind"]),
                "Dev": "Y" if "dev" in rec["envs"] else "",
                "Prod": "Y" if "prod" in rec["envs"] else "",
            })
    rows.sort(key=sort_key)
    return rows


# ---------- report ----------
def load_ignore(explicit, config_path):
    """Load ignore patterns from --ignore, else ignore_list.json in cwd or next to
    the config/engine. Returns (patterns, path_used_or_None)."""
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.append(os.path.join(os.getcwd(), "ignore_list.json"))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ignore_list.json"))
    if config_path:
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(config_path)), "ignore_list.json"))
    for p in candidates:
        if p and os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    pats = [str(x).strip().lower() for x in json.load(f) if str(x).strip()]
                return pats, p
            except Exception:
                return [], None
    return [], None


def apply_ignore(rows, patterns):
    """Drop rows matching any ignore pattern. Returns (kept, ignored_count)."""
    if not patterns:
        return rows, 0
    kept = []
    for r in rows:
        hay = (r.get("Example", "") + " " + r.get("Signature", "")).lower()
        if any(p in hay for p in patterns):
            continue
        kept.append(r)
    return kept, len(rows) - len(kept)


def build_meta(collected):
    """Run metadata for the report header: pages checked and any load failures."""
    pages = list(collected.keys())
    dev_n = sum(1 for p in collected.values() if "dev" in p)
    prod_n = sum(1 for p in collected.values() if "prod" in p)
    failures = []
    for name, envs in collected.items():
        for env, entries in envs.items():
            if any((e.get("text") or "").startswith("PAGE DID NOT LOAD") for e in entries):
                failures.append({"page": name, "env": env})
    return {"pages": len(pages), "dev": dev_n, "prod": prod_n, "failures": failures}


def meta_html(meta):
    if not meta:
        return ""
    when = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    scope = f"{meta['pages']} page(s)" + (f", dev vs prod" if meta["dev"] and meta["prod"]
            else (", prod only" if meta["prod"] else ", dev only"))
    fails = meta["failures"]
    fail_txt = ""
    if fails:
        items = ", ".join(f"{f['page']} ({f['env']})" for f in fails[:8])
        more = f" +{len(fails)-8} more" if len(fails) > 8 else ""
        fail_txt = f' · <span class="fail">{len(fails)} page(s) failed to load: {html.escape(items)}{more}</span>'
    else:
        fail_txt = ' · all pages loaded'
    return f'<p class="meta">Generated {when} · checked {scope}{fail_txt}</p>'


def build_html(rows, title="Console error triage", ignored=0, meta=None):
    data = json.dumps(rows, ensure_ascii=False)
    cols = json.dumps(CSV_COLUMNS, ensure_ascii=False)
    note = (f'<p class="note">{ignored} third-party / ignore-listed finding(s) hidden. '
            f'Edit <code>ignore_list.json</code> to change this.</p>') if ignored else ""
    tmpl = (HTML_TEMPLATE.replace("__ROWS__", data).replace("__COLS__", cols)
            .replace("__TITLE__", html.escape(title)).replace("__NOTE__", note)
            .replace("__META__", meta_html(meta)))
    return tmpl


def write_outputs(rows, out_dir, ignored=0, meta=None):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "report.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out_dir, "report.html"), "w", encoding="utf-8") as f:
        f.write(build_html(rows, ignored=ignored, meta=meta))
    # summary
    from collections import Counter
    byst = Counter(r["Status"] for r in rows)
    bysev = Counter(r["Severity"] for r in rows)
    if meta:
        print(f"Pages checked: {meta['pages']}" +
              (f"  ({len(meta['failures'])} failed to load)" if meta["failures"] else "  (all loaded)"))
    print(f"Findings: {len(rows)}" + (f"  ({ignored} hidden by ignore-list)" if ignored else ""))
    print("  By status:", dict(byst))
    print("  By severity:", dict(bysev))
    print(f"  New-on-prod High: {sum(1 for r in rows if r['Status']=='New on prod' and r['Severity']=='High')}")
    print(f"Report: {os.path.join(out_dir, 'report.html')}  and report.csv")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", nargs="?", help="config.json with dev/prod URL pairs")
    ap.add_argument("--from-json", dest="from_json", help="use already-collected JSON instead of a browser")
    ap.add_argument("--out", default="report", help="output directory")
    ap.add_argument("--save-collected", help="write the raw collected JSON here")
    ap.add_argument("--ignore", default=None, help="path to an ignore_list.json (patterns to hide)")
    ap.add_argument("--no-ignore", action="store_true", help="do not apply any ignore-list")
    ap.add_argument("--fail-on-new-high", action="store_true",
                    help="exit with code 1 if any New-on-prod High findings (for CI gating)")
    args = ap.parse_args()

    if args.from_json:
        with open(args.from_json, encoding="utf-8") as f:
            collected = json.load(f)
    else:
        if not args.config:
            sys.exit("Provide config.json, or --from-json collected.json")
        with open(args.config, encoding="utf-8") as f:
            config = json.load(f)
        collected = collect_all(config)
        if args.save_collected:
            with open(args.save_collected, "w", encoding="utf-8") as f:
                json.dump(collected, f, ensure_ascii=False, indent=1)

    meta = build_meta(collected)
    rows = triage(collected)
    ignored_n = 0
    if not args.no_ignore:
        patterns, used = load_ignore(args.ignore, args.config)
        rows, ignored_n = apply_ignore(rows, patterns)
        if used:
            print(f"Ignore-list: {used} ({len(patterns)} patterns)")
    write_outputs(rows, args.out, ignored=ignored_n, meta=meta)

    if args.fail_on_new_high:
        new_high = sum(1 for r in rows if r["Status"] == "New on prod" and r["Severity"] == "High")
        if new_high:
            print(f"FAIL: {new_high} new-on-prod High finding(s).")
            sys.exit(1)


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
 :root{--bg:#f6f7f9;--card:#fff;--ink:#1a1d21;--muted:#5b636c;--line:#e4e7eb;--accent:#2d6cdf;
  --hi:#c0392b;--hi-bg:#fbecea;--me:#b26a00;--me-bg:#fcf2e3;--lo:#5b636c;--lo-bg:#eef0f2;
  --new:#c0392b;--both:#b26a00;--devonly:#2d7d46;}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
 .wrap{max-width:1120px;margin:0 auto;padding:24px 20px 60px}
 h1{margin:0 0 4px;font-size:21px} .sub{color:var(--muted);font-size:13.5px;margin:0 0 8px}
 .meta{font-size:12.5px;color:var(--muted);margin:0 0 14px}
 .meta .fail{color:var(--hi);font-weight:600}
 .summary{display:flex;gap:16px;flex-wrap:wrap;margin:10px 0 16px}
 .stat{background:var(--card);border:1px solid var(--line);border-radius:9px;padding:10px 16px;min-width:92px}
 .stat b{display:block;font-size:20px}.stat span{font-size:12px;color:var(--muted)}
 .stat.alert b{color:var(--hi)}
 .controls{display:flex;gap:16px;align-items:flex-end;flex-wrap:wrap;margin-bottom:14px}
 .field{display:flex;flex-direction:column;gap:5px}
 .field label{font-size:12px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}
 .chips{display:flex;gap:7px;flex-wrap:wrap}
 .chip{padding:6px 12px;border:1px solid var(--line);background:#fff;border-radius:999px;font-size:13px;cursor:pointer;user-select:none}
 .chip.on{background:var(--ink);color:#fff;border-color:var(--ink)}
 .chip:not(.on){color:#9aa0a6;text-decoration:line-through;background:#fff}
 .hint{font-size:12px;color:var(--muted);margin:-2px 0 14px}
 .note{font-size:12.5px;color:var(--muted);background:#eef0f2;border:1px solid var(--line);border-radius:7px;padding:7px 12px;margin:0 0 14px}
 .note code{background:#fff;padding:1px 5px;border-radius:4px}
 .spacer{flex:1}
 button.exp{padding:9px 16px;border:0;border-radius:7px;background:var(--accent);color:#fff;font-size:14px;font-weight:600;cursor:pointer}
 button.exp:disabled{opacity:.45;cursor:not-allowed}
 .row{background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:9px;overflow:hidden}
 .rhead{display:flex;align-items:center;gap:12px;padding:11px 15px;cursor:pointer}
 .tag{font-size:11px;font-weight:700;padding:3px 8px;border-radius:5px;white-space:nowrap}
 .High{color:var(--hi);background:var(--hi-bg)}.Medium{color:var(--me);background:var(--me-bg)}.Low{color:var(--lo);background:var(--lo-bg)}
 .st{font-size:11px;font-weight:700;padding:3px 8px;border-radius:5px;white-space:nowrap}
 .st-new{color:var(--new);background:var(--hi-bg)}.st-both{color:var(--both);background:var(--me-bg)}.st-dev{color:var(--devonly);background:#e8f4ec}
 .pg{font-weight:600;font-size:14px;white-space:nowrap}
 .sig{flex:1;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12.5px;color:#333;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .caret{color:var(--muted)}
 .rbody{display:none;padding:0 15px 14px;border-top:1px solid var(--line)}
 .row.open .rbody{display:block}.row.open .caret{transform:rotate(90deg)}
 .grid{display:grid;grid-template-columns:120px 1fr;gap:4px 16px;margin-top:11px;font-size:13.5px}
 .grid dt{color:var(--muted);font-weight:600}.grid dd{margin:0;word-break:break-word}
 footer{margin-top:22px;font-size:12px;color:var(--muted);text-align:center}
 #toast{display:none;position:fixed;bottom:24px;left:50%;transform:translateX(-50%);background:var(--ink);color:#fff;padding:10px 18px;border-radius:8px;font-size:13.5px}
</style></head>
<body><div class="wrap">
 <h1>Console error triage</h1>
 <p class="sub">Dev vs Prod console &amp; network errors, grouped and prioritised. Expand a row for detail.</p>
 __META__
 __NOTE__
 <div class="summary" id="summary"></div>
 <div class="controls">
  <div class="field"><label>Status</label><div class="chips" id="stchips"></div></div>
  <div class="field"><label>Severity</label><div class="chips" id="sevchips"></div></div>
  <div class="spacer"></div><button class="exp" id="copy">Copy CSV</button>
 </div>
 <p class="hint">A dark tag is shown; a crossed-out tag is hidden. Click a tag to toggle it.</p>
 <div id="list"></div>
 <footer>Each finding is a unique error signature. "New on prod" = present on prod but not dev.</footer>
</div>
<div id="toast"></div>
<script>
const ROWS=__ROWS__, COLS=__COLS__;
const ST_ORDER=["New on prod","Prod","Both","Only on dev","Dev"], SEV_ORDER=["High","Medium","Low"];
const STATUSES=ST_ORDER.filter(s=>ROWS.some(r=>r.Status===s)).concat([...new Set(ROWS.map(r=>r.Status))].filter(s=>!ST_ORDER.includes(s)));
const SEVS=SEV_ORDER.filter(s=>ROWS.some(r=>r.Severity===s));
let actSt=new Set(STATUSES), actSev=new Set(SEVS);
function chip(c,on){return '<span class="chip'+(on?' on':'')+'" data-v="'+c+'">'+c+'</span>';}
document.getElementById('stchips').innerHTML=STATUSES.map(c=>chip(c,true)).join('');
document.getElementById('sevchips').innerHTML=SEVS.map(c=>chip(c,true)).join('');
function wire(id,set){document.getElementById(id).querySelectorAll('.chip').forEach(ch=>ch.onclick=()=>{
 const v=ch.dataset.v; if(set.has(v)){set.delete(v);ch.classList.remove('on');}else{set.add(v);ch.classList.add('on');} render();});}
wire('stchips',actSt); wire('sevchips',actSev);
const stClass=s=>s==="New on prod"?"st-new":s==="Both"?"st-both":"st-dev";
const esc=s=>String(s==null?'':s).replace(/[&<>]/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[m]));
function filtered(){return ROWS.filter(r=>actSt.has(r.Status)&&actSev.has(r.Severity));}
function render(){
 const rows=filtered();
 const high=rows.filter(r=>r.Severity==="High").length;
 let tiles='<div class="stat"><b>'+rows.length+'</b><span>Findings</span></div>'+
  '<div class="stat'+(high?' alert':'')+'"><b>'+high+'</b><span>High severity</span></div>';
 if(ROWS.some(r=>r.Status==="New on prod")){
   const np=rows.filter(r=>r.Status==="New on prod").length;
   const nph=rows.filter(r=>r.Status==="New on prod"&&r.Severity==="High").length;
   tiles+='<div class="stat"><b>'+np+'</b><span>New on prod</span></div>'+
          '<div class="stat'+(nph?' alert':'')+'"><b>'+nph+'</b><span>New on prod (High)</span></div>';
 }
 document.getElementById('summary').innerHTML=tiles;
 document.getElementById('list').innerHTML=rows.map(r=>`
  <div class="row"><div class="rhead">
    <span class="st ${stClass(r.Status)}">${r.Status}</span>
    <span class="tag ${r.Severity}">${r.Severity}</span>
    <span class="pg">${esc(r.Page)}</span>
    <span class="sig">${esc(r.Example)}</span>
    <span class="caret">▸</span></div>
   <div class="rbody"><dl class="grid">
    <dt>What this means</dt><dd>${esc(r["What this means"])}</dd>
    <dt>Kind</dt><dd>${esc(r.Kind)}</dd>
    <dt>Signature</dt><dd>${esc(r.Signature)}</dd>
    <dt>Dev</dt><dd>${r.Dev?'present':'—'}</dd>
    <dt>Prod</dt><dd>${r.Prod?'present':'—'}</dd>
   </dl></div></div>`).join('')||'<p style="color:var(--muted)">No findings match the filter.</p>';
 document.querySelectorAll('.rhead').forEach(h=>h.onclick=()=>h.parentElement.classList.toggle('open'));
 const cp=document.getElementById('copy'); cp.disabled=rows.length===0; cp.textContent=rows.length===0?'Nothing to copy':'Copy CSV';
}
function toast(m){const t=document.getElementById('toast');t.textContent=m;t.style.display='block';clearTimeout(t._t);t._t=setTimeout(()=>t.style.display='none',1600);}
function cell(v){v=String(v==null?'':v);return /[",\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v;}
document.getElementById('copy').onclick=()=>{
 const rows=filtered();const csv=[COLS.join(',')].concat(rows.map(r=>COLS.map(c=>cell(r[c])).join(','))).join('\n');
 if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(csv).then(()=>toast('Copied '+rows.length+' rows')).catch(()=>fb(csv));}else fb(csv);
 function fb(t){const ta=document.createElement('textarea');ta.value=t;document.body.appendChild(ta);ta.select();try{document.execCommand('copy');toast('Copied '+rows.length+' rows');}catch(e){toast('Press Ctrl/Cmd+C');}setTimeout(()=>ta.remove(),100);}
};
render();
</script></body></html>"""


if __name__ == "__main__":
    main()
