"""Live dashboard for replay runs: reads out/serving/live_*.json (written every trace minute).

  python src/serving/dashboard.py --dir out/serving --port 8050    # open http://127.0.0.1:8050
"""
import argparse
import glob
import json
import os

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>InferFlow Live</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
:root{--bg:#0f1419;--panel:#171d24;--ink:#e6edf3;--mute:#8b98a5;--load:#e8a33d;--cap:#3fb68b;--fc:#6aa9ff;--bad:#ef5f5f}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.4 system-ui,Segoe UI,sans-serif}
header{padding:14px 20px;display:flex;gap:16px;align-items:baseline;flex-wrap:wrap}
h1{font-size:20px;margin:0} .mute{color:var(--mute)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:14px;padding:0 16px 16px}
.col{background:var(--panel);border-radius:10px;padding:12px}
.col h2{margin:0 0 6px;font-size:16px} .kpis{display:flex;gap:18px;margin:6px 0 10px;flex-wrap:wrap}
.kpi b{display:block;font-size:22px} .kpi span{color:var(--mute);font-size:12px}
canvas{max-height:200px} select{background:var(--panel);color:var(--ink);border:1px solid #2b3540;border-radius:6px;padding:4px}
</style></head><body>
<header><h1>InferFlow · forecast-driven GPU autoscaling</h1>
<span class="mute">Qwen 3.5 9B replicas · real cold starts · trace replay</span>
<span>Left <select id="a"></select> Right <select id="b"></select></span></header>
<div class="grid"><div class="col" id="colA"></div><div class="col" id="colB"></div></div>
<script>
const charts={};
function col(id){const el=document.getElementById(id);el.innerHTML=`<h2></h2><div class="kpis"></div>
<canvas id="${id}l"></canvas><canvas id="${id}r"></canvas><canvas id="${id}t"></canvas>`;}
function mk(id,ds,opts={}){return new Chart(document.getElementById(id),{type:'line',data:{labels:[],datasets:ds},
 options:{animation:false,responsive:true,plugins:{legend:{labels:{color:'#c9d4de',boxWidth:10}}},
 scales:{x:{ticks:{color:'#8b98a5'},grid:{color:'#222b34'}},y:{beginAtZero:true,ticks:{color:'#8b98a5'},grid:{color:'#222b34'},...opts}}}})}
function setup(id){col(id);charts[id]={
 l:mk(id+'l',[{label:'load (tok/min)',borderColor:'#e8a33d',pointRadius:0,data:[]},
   {label:'ready capacity',borderColor:'#3fb68b',stepped:true,pointRadius:0,data:[]},
   {label:'LSTM forecast (t+h)',borderColor:'#6aa9ff',borderDash:[5,4],pointRadius:0,data:[]}]),
 r:mk(id+'r',[{label:'ready replicas',borderColor:'#3fb68b',stepped:true,pointRadius:0,data:[]},
   {label:'starting (cold start)',borderColor:'#e8a33d',stepped:true,pointRadius:0,data:[]},
   {label:'policy wants',borderColor:'#8b98a5',borderDash:[3,3],stepped:true,pointRadius:0,data:[]}]),
 t:mk(id+'t',[{label:'p95 TTFT (s)',borderColor:'#ef5f5f',pointRadius:1,data:[]},
   {label:'SLO',borderColor:'#8b98a5',borderDash:[6,4],pointRadius:0,data:[]}])}}
function draw(id,run){const c=charts[id];if(!run){return}
 const el=document.getElementById(id),m=run.minutes,lab=m.map(x=>x.minute);
 el.querySelector('h2').textContent=`${run.policy.toUpperCase()}  ·  ${run.tag}`;
 const tt=m.map(x=>x.prev_min_p95_ttft).filter(x=>x!=null),ok=tt.filter(x=>x<=run.slo_ttft).length;
 const repmin=m.reduce((s,x)=>s+x.ready+x.starting,0);
 el.querySelector('.kpis').innerHTML=`<div class="kpi"><b>${m.length}/${run.minutes_total}</b><span>minutes</span></div>
 <div class="kpi"><b>${tt.length?(100*ok/tt.length).toFixed(1):'–'}%</b><span>minutes p95 TTFT ≤ ${run.slo_ttft}s</span></div>
 <div class="kpi"><b>${tt.length?Math.max(...tt).toFixed(1):'–'}s</b><span>worst p95 TTFT</span></div>
 <div class="kpi"><b>${repmin}</b><span>replica-minutes</span></div><div class="kpi"><b>${run.horizon} min</b><span>horizon</span></div>`;
 const set=(ch,arr)=>{ch.data.labels=lab;arr.forEach((a,i)=>ch.data.datasets[i].data=a);ch.update()};
 set(c.l,[m.map(x=>x.issued_tok),m.map(x=>x.capacity_tok),m.map(x=>x.forecast_tok_h)]);
 set(c.r,[m.map(x=>x.ready),m.map(x=>x.starting),m.map(x=>x.desired)]);
 set(c.t,[m.map(x=>x.prev_min_p95_ttft),m.map(()=>run.slo_ttft)]);}
async function tick(){const runs=await (await fetch('api/runs')).json();
 for(const s of ['a','b']){const sel=document.getElementById(s),cur=sel.value;
  sel.innerHTML=runs.map(r=>`<option ${r===cur?'selected':''}>${r}</option>`).join('');
  const want=new URLSearchParams(location.search).get(s);   // ?a=<run>&b=<run> picks the panels
  if(!cur&&want&&runs.includes(want))sel.value=want;
  else if(!cur&&runs.length)sel.value=runs[s==='a'?0:Math.min(1,runs.length-1)];}
 for(const [s,id] of [['a','colA'],['b','colB']]){const v=document.getElementById(s).value;
  if(v)draw(id,await (await fetch('api/run/'+encodeURIComponent(v))).json());}}
setup('colA');setup('colB');tick();setInterval(tick,3000);
</script></body></html>"""


def build(d):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return PAGE

    @app.get("/api/runs")
    def runs():
        fs = sorted(glob.glob(f"{d}/live_*.json"), key=os.path.getmtime, reverse=True)
        return [os.path.basename(f)[5:-5] for f in fs]

    @app.get("/api/run/{tag}")
    def run(tag: str):
        f = f"{d}/live_{os.path.basename(tag)}.json"
        return JSONResponse(json.load(open(f))) if os.path.exists(f) else JSONResponse({}, 404)

    return app


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dir", default="out/serving")
    p.add_argument("--port", type=int, default=8050)
    a = p.parse_args()
    uvicorn.run(build(a.dir), host="127.0.0.1", port=a.port, log_level="warning")
