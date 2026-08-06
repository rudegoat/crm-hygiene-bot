"""Web demo: hygiene dashboard. Run audits and fixes from the browser."""
import logging

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse

from app import config
from app.ratelimit import RateLimited, check, client_id_from
from app.runner import run

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="crm-hygiene-bot", version="1.0.0")


@app.get("/health")
def health():
    return {"status": "ok", "mock": config.MOCK}


@app.post("/run")
def run_endpoint(payload: dict, request: Request,
                 x_webhook_secret: str = Header(default="")):
    if config.WEBHOOK_SECRET and x_webhook_secret != config.WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="invalid access key")
    try:
        check(client_id_from(request))   # a fix pass writes to a live CRM
    except RateLimited as limited:
        raise HTTPException(status_code=429, detail=str(limited),
                            headers={"Retry-After": str(limited.retry_after)})
    dry_run = bool(payload.get("dry_run", True))
    limit = payload.get("limit") or 200
    return run(dry_run=dry_run, limit=int(limit))


PAGE = """<!doctype html>
<html><head><title>CRM Hygiene Bot — live demo</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 :root{--ink:#16232e;--mut:#5c6b78;--line:#dde4ea;--brand:#1f4e5f;--bad:#b3392e}
 *{box-sizing:border-box}
 body{font-family:system-ui,sans-serif;background:#f2f5f7;color:var(--ink);margin:0;
      padding:2.5rem 1rem;display:flex;flex-direction:column;align-items:center;gap:1.25rem}
 .card{background:#fff;border:1px solid var(--line);border-radius:12px;
       box-shadow:0 2px 10px rgba(22,35,46,.06);padding:1.75rem;width:100%;max-width:760px}
 h1{font-size:1.25rem;margin:0 0 .25rem}
 .sub{color:var(--mut);font-size:.85rem;margin:0 0 1.25rem}
 .row{display:flex;gap:.75rem;flex-wrap:wrap}
 button{padding:.7rem 1.1rem;border:0;border-radius:8px;background:var(--brand);
        color:#fff;font:inherit;font-weight:600;cursor:pointer}
 button.ghost{background:#eaf1f4;color:var(--brand)}
 button:disabled{opacity:.6;cursor:wait}
 .stats{display:flex;gap:1.5rem;margin:1rem 0;flex-wrap:wrap}
 .stat b{font-size:1.6rem;display:block}
 .stat span{color:var(--mut);font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}
 pre{background:#f7f9fa;border:1px solid var(--line);border-radius:8px;padding:1rem;
     overflow-x:auto;font-size:.8rem;white-space:pre-wrap}
 .err{color:var(--bad);font-weight:600}
</style></head><body>
<div class="card">
 <h1>CRM Hygiene Bot</h1>
 <p class="sub">Audits the CRM for duplicates, format violations, and missing critical
 fields — then fixes what's safe to fix, with a full before/after audit trail.
 Nightly in production; on demand here.</p>
 <div class="row">
  <button id="dry" class="ghost">Run audit (dry-run)</button>
  <button id="fix">Run fix pass</button>
 </div>
</div>
<div class="card" id="result" style="display:none"></div>
<script>
/* Access key handling.
   Accept ?key=... once, remember it in localStorage, then strip it from the
   URL so a live access key never sits in the address bar during a screen
   share. Every later visit reads it from storage, so refreshing or typing
   the bare domain keeps working. */
const KEY_STORE='gtm_demo_key';
(function(){
  const p=new URLSearchParams(location.search).get('key');
  if(p){localStorage.setItem(KEY_STORE,p);history.replaceState({},'',location.pathname);}
})();
function demoKey(){return localStorage.getItem(KEY_STORE)||'';}
function promptForKey(){
  const k=prompt('Demo access key (stored in this browser only):','');
  if(k){localStorage.setItem(KEY_STORE,k.trim());location.reload();}
}
function keyBanner(){
  if(demoKey())return;
  const b=document.createElement('div');
  b.style.cssText='background:#fff6e5;border:1px solid #f0c775;border-radius:10px;'+
    'padding:.9rem 1.1rem;max-width:880px;width:100%;font-size:.88rem;color:#6b4e00';
  b.innerHTML='This demo is access-key gated so strangers cannot spend its vendor credits. '+
    '<button style="margin-left:.6rem;padding:.35rem .8rem;border:0;border-radius:6px;'+
    'background:#1f4e5f;color:#fff;font:inherit;font-weight:600;cursor:pointer" '+
    'onclick="promptForKey()">Enter key</button>';
  document.body.insertBefore(b,document.body.firstChild);
}
document.addEventListener('DOMContentLoaded',keyBanner);
const out = document.getElementById('result');
async function go(dry){
  const btns=[...document.querySelectorAll('button')];
  btns.forEach(b=>b.disabled=true);
  out.style.display='block';
  out.innerHTML='<p class="sub">Scanning portal, matching duplicates, checking formats…</p>';
  try{
    const key=demoKey();
    const res=await fetch('/run',{method:'POST',
      headers:{'Content-Type':'application/json','X-Webhook-Secret':key},
      body:JSON.stringify({dry_run:dry})});
    const d=await res.json();
    if(!res.ok){out.innerHTML='<p class="err">'+(res.status===401?'Access key missing or invalid.':JSON.stringify(d.detail))+'</p>';}
    else{
      out.innerHTML=
       '<div class="stats">'+
        '<div class="stat"><b>'+d.contacts+'</b><span>contacts scanned</span></div>'+
        '<div class="stat"><b>'+d.companies+'</b><span>companies scanned</span></div>'+
        '<div class="stat"><b>'+d.normalized+'</b><span>fields normalized</span></div>'+
        '<div class="stat"><b>'+d.merged+'</b><span>dupes merged</span></div>'+
        '<div class="stat"><b>'+d.skipped_missing+'</b><span>flagged missing</span></div>'+
       '</div><pre>'+d.report.replace(/</g,'&lt;')+'</pre>';
    }
  }catch(e){out.innerHTML='<p class="err">'+e+'</p>';}
  btns.forEach(b=>b.disabled=false);
}
document.getElementById('dry').onclick=()=>go(true);
document.getElementById('fix').onclick=()=>{
  if(confirm('Apply fixes to the CRM? Merges cannot be undone.')) go(false);
};
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def page():
    return PAGE


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8001)
