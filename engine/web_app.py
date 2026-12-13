#!/usr/bin/env python3
"""
Console error triage — web UI.

A small local web page: type a URL (optionally a second URL to compare against,
e.g. dev vs prod), click Check, and the issues are shown right underneath, using
the same collection, severity and report logic as console_triage.py.

Run (from the engine folder):
    python web_app.py
then open http://localhost:8000 in your browser.  Ctrl+C to stop.

Optional:  python web_app.py --port 9000
Only the URLs you type are opened. Nothing leaves your machine except those page loads.
"""
import argparse, json, os, sys, traceback
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from console_triage import (collect_page, triage, build_meta, load_ignore,
                            apply_ignore, build_html)


def valid_url(u):
    try:
        p = urlparse(u)
        return p.scheme in ("http", "https") and bool(p.netloc)
    except Exception:
        return False


def run_check(url, compare_url, use_ignore):
    """Open the page(s) in a headless browser and return the triage report HTML."""
    from playwright.sync_api import sync_playwright
    name = urlparse(url).path or "/"
    envs = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context()
        if compare_url:
            envs["dev"] = collect_page(context, compare_url, "dev")
        envs["prod"] = collect_page(context, url, "prod")
        browser.close()
    collected = {name: envs}
    meta = build_meta(collected)
    rows = triage(collected)
    ignored = 0
    if use_ignore:
        patterns, _ = load_ignore(None, None)
        rows, ignored = apply_ignore(rows, patterns)
    return build_html(rows, title=f"Triage — {url}", ignored=ignored, meta=meta), len(rows)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE)
        else:
            self._send(404, "Not found", "text/plain")

    def do_POST(self):
        if self.path != "/check":
            return self._send(404, "Not found", "text/plain")
        try:
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n) or b"{}")
            url = (req.get("url") or "").strip()
            cmp_url = (req.get("compare") or "").strip()
            if not valid_url(url):
                return self._send(400, json.dumps({"error": "Enter a full URL starting with http:// or https://"}), "application/json")
            if cmp_url and not valid_url(cmp_url):
                return self._send(400, json.dumps({"error": "The compare URL must start with http:// or https://"}), "application/json")
            print(f"Checking {url}" + (f"  vs  {cmp_url}" if cmp_url else ""))
            report, count = run_check(url, cmp_url, bool(req.get("ignore", True)))
            print(f"  -> {count} finding(s)")
            self._send(200, json.dumps({"report": report, "count": count}), "application/json")
        except Exception as e:
            traceback.print_exc()
            self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}), "application/json")

    def log_message(self, *a):
        pass  # keep the terminal quiet; run_check prints its own progress


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Console Error Triage Agent</title>
<style>
 :root{--bg:#f6f7f9;--card:#fff;--ink:#1a1d21;--muted:#5b636c;--line:#e4e7eb;--accent:#2d6cdf;--hi:#c0392b}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
 .top{max-width:1120px;margin:0 auto;padding:28px 20px 6px}
 h1{margin:0 0 4px;font-size:22px} .sub{color:var(--muted);font-size:14px;margin:0 0 18px}
 form{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px}
 label{display:block;font-size:12px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.03em;margin:0 0 5px}
 input[type=url]{width:100%;padding:11px 13px;font-size:15px;border:1px solid #cfd4da;border-radius:8px;outline:none}
 input[type=url]:focus{border-color:var(--accent);box-shadow:0 0 0 3px #2d6cdf22}
 .row{display:flex;gap:12px;align-items:flex-end}
 .row > div{flex:1}
 button{padding:11px 22px;border:0;border-radius:8px;background:var(--accent);color:#fff;font-size:15px;font-weight:600;cursor:pointer;white-space:nowrap}
 button:disabled{opacity:.5;cursor:wait}
 .more{margin-top:12px;font-size:13.5px;color:var(--muted)}
 .more summary{cursor:pointer;color:var(--accent)}
 .more .inner{margin-top:10px;display:grid;gap:10px}
 .chk{display:flex;gap:8px;align-items:center;font-size:13.5px;color:var(--ink);text-transform:none;letter-spacing:0;font-weight:400}
 #status{margin:14px 0 0;font-size:14px;color:var(--muted);min-height:20px}
 #status.err{color:var(--hi);font-weight:600}
 .spin{display:inline-block;width:14px;height:14px;border:2px solid #c9d3e6;border-top-color:var(--accent);border-radius:50%;animation:s 0.8s linear infinite;vertical-align:-2px;margin-right:8px}
 @keyframes s{to{transform:rotate(360deg)}}
 iframe{display:block;width:100%;border:0;min-height:0}
</style></head>
<body>
<div class="top">
 <h1>Console Error Triage Agent</h1>
 <p class="sub">Enter a page URL and click Check. The page is opened in a headless browser and its console errors, JS exceptions and failed network requests are listed below.</p>
 <form id="f">
  <div class="row">
   <div><label for="url">Page URL</label>
    <input type="url" id="url" placeholder="https://www.example.com/" required autofocus></div>
   <button id="go" type="submit">Check</button>
  </div>
  <details class="more"><summary>More options</summary>
   <div class="inner">
    <div><label for="cmp">Compare with (optional — e.g. the dev/staging version of the same page)</label>
     <input type="url" id="cmp" placeholder="https://dev.example.com/"></div>
    <label class="chk"><input type="checkbox" id="ign" checked> Hide third-party tracker/ad noise (ignore_list.json)</label>
   </div>
  </details>
 </form>
 <div id="status"></div>
</div>
<iframe id="out" title="Results"></iframe>
<script>
const f=document.getElementById('f'), go=document.getElementById('go'),
      st=document.getElementById('status'), out=document.getElementById('out');
function fit(){try{const d=out.contentDocument; if(d&&d.body){out.style.height=(d.documentElement.scrollHeight+20)+'px';}}catch(e){}}
out.addEventListener('load',()=>{fit(); try{new ResizeObserver(fit).observe(out.contentDocument.body);}catch(e){}});
f.onsubmit=async(ev)=>{
 ev.preventDefault();
 const url=document.getElementById('url').value.trim(), compare=document.getElementById('cmp').value.trim(),
       ignore=document.getElementById('ign').checked;
 go.disabled=true; st.className=''; out.srcdoc=''; out.style.height='0';
 st.innerHTML='<span class="spin"></span>Opening the page and collecting errors… (usually 5–40 seconds)';
 const t0=Date.now();
 try{
  const r=await fetch('/check',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url,compare,ignore})});
  const j=await r.json();
  if(!r.ok) throw new Error(j.error||('HTTP '+r.status));
  st.textContent=j.count+' finding(s) · checked in '+((Date.now()-t0)/1000).toFixed(1)+'s';
  out.srcdoc=j.report;
 }catch(e){st.className='err'; st.textContent='Error: '+e.message;}
 finally{go.disabled=false;}
};
</script>
</body></html>"""


def main():
    ap = argparse.ArgumentParser(description="Web UI for the console error triage agent")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    srv = HTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Console Error Triage Agent — open http://localhost:{args.port}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
