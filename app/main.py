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


@app.get("/", response_class=HTMLResponse)
def page():
    return PAGE


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8001)
