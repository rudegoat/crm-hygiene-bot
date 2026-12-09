"""Web demo: hygiene dashboard. Run audits and fixes from the browser."""
import logging

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import config
from app.ratelimit import RateLimited, check, client_id_from
from app.runner import run

logging.basicConfig(level=logging.INFO)


def _wants_html(request: Request) -> bool:
    """Browser page loads ask for text/html. API clients get JSON errors."""
    accept = request.headers.get("accept", "")
    if "text/html" not in accept:
        return False
    html_at = accept.find("text/html")
    json_at = accept.find("application/json")
    return json_at == -1 or html_at < json_at


PAGE = """<!doctype html>
<html><head><title>CRM Hygiene Bot — live demo on demo data</title>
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
 .err{color:var(--bad);font-weight:600}
 .report{font-size:.86rem;line-height:1.5}
 .report h1{font-size:1.05rem;margin:0 0 .2rem}
 .report h2{font-size:.92rem;color:var(--brand);margin:1.4rem 0 .4rem;
            padding-bottom:.2rem;border-bottom:1px solid var(--line)}
 .report em{color:var(--mut);font-style:normal;font-size:.8rem}
 .report ul{margin:.4rem 0;padding-left:1.2rem}
 .report li{margin:.25rem 0}
 .tablewrap{max-height:340px;overflow:auto;border:1px solid var(--line);
            border-radius:8px;margin:.5rem 0}
 .report table{width:100%;border-collapse:collapse;font-size:.8rem}
 .report th{position:sticky;top:0;background:#f2f5f7;text-align:left;
            padding:.45rem .55rem;border-bottom:1px solid var(--line);
            font-size:.72rem;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}
 .report td{padding:.4rem .55rem;border-bottom:1px solid #eef2f4;
            font-variant-numeric:tabular-nums}
 .report tr:last-child td{border-bottom:0}
 .report code{background:#eef2f4;padding:.05rem .3rem;border-radius:4px}

 .stack{margin-top:.2rem}
 .stack h2{font-size:.95rem;margin:0 0 .15rem}
 .stack .grp{display:flex;flex-wrap:wrap;gap:.35rem;align-items:center;margin:.55rem 0}
 .stack .lbl{font-size:.7rem;text-transform:uppercase;letter-spacing:.05em;
             color:var(--mut);min-width:96px}
 .tag{display:inline-block;border-radius:6px;padding:.2rem .55rem;font-size:.75rem;
      font-weight:600;border:1px solid var(--line);background:#fbfcfd;color:var(--ink)}
 .tag.api{background:#eaf1f4;border-color:#cfe0e6;color:var(--brand)}
 .tag.ai{background:#f3ecfa;border-color:#e0d0f0;color:#5b3d8a}
 .tag.py{background:#eef5ee;border-color:#d3e6d3;color:#2c6b3f}
 .stack .note{font-size:.78rem;color:var(--mut);margin:.7rem 0 0;line-height:1.5}
 .stack a{color:var(--brand)}
 .outcome{font-weight:600;font-size:1.02rem;line-height:1.45;margin:0 0 .85rem}
 .keybar{display:flex;gap:.6rem;flex-wrap:wrap;align-items:center;margin:0 0 .85rem}
 .keybar input{flex:1 1 180px;min-width:160px;padding:.65rem .75rem;border:1px solid var(--line);
               border-radius:8px;font:inherit;color:var(--ink);background:#fff}
 .keybar input.bad{border-color:var(--bad);outline:2px solid rgba(179,57,46,.15)}
 .lock{font-size:.72rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase;
       border-radius:6px;padding:.4rem .6rem;border:1px solid var(--line)}
 .lock.on{background:#eef5ee;border-color:#d3e6d3;color:#2c6b3f}
 .lock.off{background:#fff6e5;border-color:#f0c775;color:#6b4e00}
 .keyhint{font-size:.8rem;color:var(--mut)}
 .keyhint a{color:var(--brand)}
 .keymsg{color:var(--bad);font-size:.85rem;font-weight:600;margin:0 0 .85rem}
</style></head><body>
<div class="card" id="access">
 <p class="outcome">Audits and fixes CRM duplicates, titles, phones, countries, and missing fields. On demo data: 168 contacts, 168 companies, 876 findings — 341 field normalizations, 147 duplicate merges, 288 missing critical fields.</p>
 <h1>CRM Hygiene Bot</h1>
 <p class="sub">Audits the CRM for duplicates, format violations, and missing critical
 fields — then fixes what's safe to fix, with a full before/after audit trail.
 Live demo instance on demo data (invented contacts, real HubSpot API).</p>
 <form id="keyform" class="keybar" autocomplete="off">
  <span id="lockstate" class="lock off">Locked</span>
  <input id="keyinput" type="password" placeholder="Demo access key" aria-label="Demo access key" autocomplete="off" spellcheck="false">
  <button id="savekey" type="submit">Save key</button>
  <span class="keyhint">No key? Request access: <a href="mailto:surajsantlaniwork@gmail.com">surajsantlaniwork@gmail.com</a></span>
 </form>
 <p id="keymsg" class="keymsg" hidden></p>
 <div class="row">
  <button id="dry" class="ghost" type="button">Run audit (dry-run)</button>
  <button id="fix" type="button">Run fix pass</button>
 </div>
</div>
<div class="card" id="result" style="display:none"></div>
<div class="card stack">
 <h2>Built with</h2>
 <div class="grp"><span class="lbl">Runtime</span><span class="tag py">Python 3.12</span><span class="tag py">FastAPI</span><span class="tag py">Vercel serverless</span></div><div class="grp"><span class="lbl">CRM</span><span class="tag api">HubSpot CRM API v3</span><span class="tag api">native merge endpoint</span><span class="tag api">batch create</span></div><div class="grp"><span class="lbl">Messaging</span><span class="tag api">Slack webhooks</span></div><div class="grp"><span class="lbl">Scheduling</span><span class="tag api">GitHub Actions cron</span></div><div class="grp"><span class="lbl">Libraries</span><span class="tag py">httpx</span><span class="tag py">rapidfuzz</span><span class="tag py">tenacity</span><span class="tag py">Faker</span><span class="tag py">pytest</span></div>
 <p class="note">No LLM here either - duplicate detection and normalization are deterministic, because a data-quality bot has to be explainable and repeatable &middot;
 <a href="https://github.com/rudegoat/crm-hygiene-bot" target="_blank" rel="noopener">Source on GitHub</a></p>
</div>

<script>
/* Access key handling.
   Accept ?key=... once, remember it in localStorage, then strip it from the
   URL so a live access key never sits in the address bar during a screen
   share. Every later visit reads it from storage, so refreshing or typing
   the bare domain keeps working. The field on this page writes that same key. */
const KEY_STORE='gtm_demo_key';
(function(){
  const p=new URLSearchParams(location.search).get('key');
  if(p){localStorage.setItem(KEY_STORE,p.trim());history.replaceState({},'',location.pathname);}
})();
function demoKey(){return (localStorage.getItem(KEY_STORE)||'').trim();}
function renderKeyState(){
  const locked=!demoKey();
  const badge=document.getElementById('lockstate');
  badge.textContent=locked?'Locked':'Unlocked';
  badge.className='lock '+(locked?'off':'on');
  const input=document.getElementById('keyinput');
  if(locked) input.value='';
  else if(!input.value) input.value=demoKey();
}
function clearKeyError(){
  document.getElementById('keyinput').classList.remove('bad');
  const msg=document.getElementById('keymsg');
  msg.hidden=true;
  msg.textContent='';
}
function saveKey(){
  const input=document.getElementById('keyinput');
  const k=(input.value||'').trim();
  if(k) localStorage.setItem(KEY_STORE,k);
  else localStorage.removeItem(KEY_STORE);
  clearKeyError();
  renderKeyState();
}
function showKeyError(){
  const input=document.getElementById('keyinput');
  const msg=document.getElementById('keymsg');
  input.classList.add('bad');
  msg.hidden=false;
  msg.textContent='The access key was missing or not accepted. Enter it here and click Save key, then try again.';
  document.getElementById('access').scrollIntoView({block:'center'});
  input.focus();
}
document.getElementById('keyform').addEventListener('submit',function(e){e.preventDefault();saveKey();});
renderKeyState();
/* The bot emits a Markdown report; render it rather than dumping the source.
   Line-oriented so tables, headings and lists can be mixed freely. */
function md(src){
  const esc=s=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;');
  const inline=s=>esc(s).replace(/\\*\\*(.+?)\\*\\*/g,'<b>$1</b>')
                        .replace(/`(.+?)`/g,'<code>$1</code>')
                        .replace(/^_(.+)_$/,'<em>$1</em>');
  const cells=l=>l.replace(/^\\||\\|$/g,'').split('|').map(c=>c.trim());
  const isSep=l=>/^\\|[\\s:|-]+\\|?$/.test(l);
  const lines=src.split('\\n');
  const out=[];let i=0,list=false;
  const closeList=()=>{if(list){out.push('</ul>');list=false;}};
  while(i<lines.length){
    const line=lines[i].trim();
    if(!line){closeList();i++;continue;}
    if(line.startsWith('|')){                       /* table block */
      closeList();
      const rows=[];
      while(i<lines.length && lines[i].trim().startsWith('|')){
        if(!isSep(lines[i].trim())) rows.push(cells(lines[i].trim()));
        i++;
      }
      if(rows.length){
        const head=rows.shift();
        out.push('<div class="tablewrap"><table><thead><tr>'+
          head.map(h=>'<th>'+inline(h)+'</th>').join('')+'</tr></thead><tbody>'+
          rows.map(r=>'<tr>'+r.map(c=>'<td>'+inline(c)+'</td>').join('')+'</tr>').join('')+
          '</tbody></table></div>');
      }
      continue;
    }
    let m;
    if((m=line.match(/^#\\s+(.*)$/))){closeList();out.push('<h1>'+inline(m[1])+'</h1>');}
    else if((m=line.match(/^##+\\s*(.*)$/))){closeList();out.push('<h2>'+inline(m[1])+'</h2>');}
    else if((m=line.match(/^[-*]\\s+(.*)$/))){
      if(!list){out.push('<ul>');list=true;}
      out.push('<li>'+inline(m[1])+'</li>');
    }
    else{closeList();out.push('<p>'+inline(line)+'</p>');}
    i++;
  }
  closeList();
  return out.join('');
}
const out = document.getElementById('result');
async function go(dry){
  const btns=[document.getElementById('dry'),document.getElementById('fix')];
  btns.forEach(b=>b.disabled=true);
  clearKeyError();
  out.style.display='block';
  out.innerHTML='<p class="sub">Scanning portal, matching duplicates, checking formats…</p>';
  try{
    const key=demoKey();
    const res=await fetch('/run',{method:'POST',
      headers:{'Content-Type':'application/json','X-Webhook-Secret':key},
      body:JSON.stringify({dry_run:dry})});
    const d=await res.json();
    if(!res.ok){
      if(res.status===401){
        showKeyError();
        out.innerHTML='<p class="err">The access key was missing or not accepted. Enter it in the access key field above and click Save key, then try again.</p>';
      }else{
        out.innerHTML='<p class="err">'+JSON.stringify(d.detail)+'</p>';
      }
    }
    else{
      out.innerHTML=
       '<div class="stats">'+
        '<div class="stat"><b>'+d.contacts+'</b><span>contacts scanned</span></div>'+
        '<div class="stat"><b>'+d.companies+'</b><span>companies scanned</span></div>'+
        '<div class="stat"><b>'+d.normalized+'</b><span>fields normalized</span></div>'+
        '<div class="stat"><b>'+d.merged+'</b><span>dupes merged</span></div>'+
        '<div class="stat"><b>'+d.skipped_missing+'</b><span>flagged missing</span></div>'+
       '</div><div class="report">'+md(d.report)+'</div>';
    }
  }catch(e){out.innerHTML='<p class="err">'+e+'</p>';}
  btns.forEach(b=>b.disabled=false);
}
document.getElementById('dry').onclick=()=>go(true);
document.getElementById('fix').onclick=()=>{
  if(confirm('Apply fixes to the CRM? Merges cannot be undone.')) go(false);
};
</script></body></html>"""


NOT_FOUND_PAGE = """<!doctype html>
<html><head><title>Page not found — CRM Hygiene Bot</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 :root{--ink:#16232e;--mut:#5c6b78;--line:#dde4ea;--brand:#1f4e5f}
 *{box-sizing:border-box}
 body{font-family:system-ui,sans-serif;background:#f2f5f7;color:var(--ink);margin:0;
      padding:2.5rem 1rem;display:flex;justify-content:center}
 .card{background:#fff;border:1px solid var(--line);border-radius:12px;
       box-shadow:0 2px 10px rgba(22,35,46,.06);padding:1.75rem;width:100%;max-width:760px}
 h1{font-size:1.25rem;margin:0 0 .25rem}
 .sub{color:var(--mut);font-size:.85rem;margin:0 0 1.25rem;line-height:1.5}
 a.btn{display:inline-block;padding:.7rem 1.1rem;border-radius:8px;background:var(--brand);
       color:#fff;font-weight:600;text-decoration:none}
</style></head><body>
<div class="card">
 <h1>Page not found</h1>
 <p class="sub">That address isn't part of this demo. The hygiene dashboard lives on the home page.</p>
 <a class="btn" href="/">Back to the demo</a>
</div>
</body></html>"""


def create_app() -> FastAPI:
    """App factory. Docs routes exist only when ENABLE_API_DOCS is set."""
    docs_on = config.ENABLE_API_DOCS
    application = FastAPI(
        title="crm-hygiene-bot",
        version="1.0.0",
        docs_url="/docs" if docs_on else None,
        redoc_url="/redoc" if docs_on else None,
        openapi_url="/openapi.json" if docs_on else None,
    )

    @application.get("/health")
    def health():
        return {"status": "ok", "mock": config.MOCK}

    @application.post("/run")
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

    @application.get("/", response_class=HTMLResponse)
    def page():
        return PAGE

    @application.exception_handler(StarletteHTTPException)
    async def html_aware_http_exception_handler(request: Request, exc: StarletteHTTPException):
        # Browser navigations get a page. API clients keep the JSON body,
        # including 401/429 from the access key and rate limiter.
        if exc.status_code == 404 and _wants_html(request):
            return HTMLResponse(NOT_FOUND_PAGE, status_code=404)
        return await http_exception_handler(request, exc)

    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8001)
