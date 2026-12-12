"""Presentation dashboard for replay runs: two runs side by side (e.g. reactive vs hybrid).

Reads live_<tag>.json (rewritten every trace minute by replay.py, so a running replay updates live) from one
or more directories; for finished runs, replay_<tag>.json adds the per-minute count of late responses.

  python src/serving/dashboard.py --dir out/serving out/aws_gpu/replay --port 8050
  open http://127.0.0.1:8050/?a=aws_l4_reactive&b=aws_l4_hybrid&play=1

URL options: a, b = run tags for the left / right panel; play=1 animates a finished run from minute 0
(speed=<trace minutes per second>, default 2; space bar pauses / resumes); full=1 also shows the GPU-count chart.
Chart.js is served from src/serving/static/ so the page works offline.
"""
import argparse
import glob
import json
import os

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>InferFlow · autoscaling demo</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<script src="static/chart.umd.min.js"></script>
<style>
:root{--bg:#0f1419;--panel:#171d24;--ink:#e6edf3;--mute:#8b98a5;--load:#e8a33d;--cap:#3fb68b;--fc:#6aa9ff;--bad:#ef5f5f;--good:#3fb68b}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.4 system-ui,Segoe UI,sans-serif}
header{padding:12px 20px;display:flex;gap:18px;align-items:center;flex-wrap:wrap}
h1{font-size:22px;margin:0} .mute{color:var(--mute)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;padding:0 16px 16px}
.col{background:var(--panel);border-radius:12px;padding:14px 16px}
.col h2{margin:0;font-size:22px} .col .sub{color:var(--mute);font-size:15px;margin:2px 0 8px}
.story{font-size:18px;margin:6px 0 10px;min-height:2.6em}
.story b.bad{color:var(--bad)} .story b.good{color:var(--good)}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:0 0 10px}
.kpi{background:#1e262f;border-radius:8px;padding:8px 10px}
.kpi b{display:block;font-size:28px} .kpi span{color:var(--mute);font-size:13px}
.kpi.bad b{color:var(--bad)} .kpi.good b{color:var(--good)}
.ct{font-size:14px;color:var(--mute);margin:8px 0 2px} canvas{max-height:210px}
select,button{background:var(--panel);color:var(--ink);border:1px solid #2b3540;border-radius:6px;padding:5px 8px;font-size:14px}
button{cursor:pointer} #clock{font-size:18px;font-variant-numeric:tabular-nums}
</style></head><body>
<header><h1>InferFlow · adding GPUs before traffic arrives</h1>
<span>Left <select id="a"></select> Right <select id="b"></select></span>
<button id="play">▶ Play from minute 0</button><span id="clock" class="mute"></span></header>
<div class="grid"><div class="col" id="colA"></div><div class="col" id="colB"></div></div>
<script>
const Q=new URLSearchParams(location.search), FULL=Q.get('full')==='1', SPEED=+(Q.get('speed')||2);
const NAMES={reactive:['Reactive scaling','adds a GPU when traffic is already too high'],
  hybrid:['InferFlow hybrid','adds a GPU when the 3-minute LSTM forecast says traffic will rise'],
  lstm:['LSTM forecast only','scales on the 3-minute q0.9 forecast alone']};
// shade minutes in which users waited longer than the target (red background band)
const shade={id:'shade',beforeDatasetsDraw(ch){const bad=ch.$bad;if(!bad)return;const {ctx,chartArea:a,scales:{x}}=ch;
  ctx.save();ctx.fillStyle='rgba(239,95,95,0.18)';const w=x.getPixelForValue(1)-x.getPixelForValue(0);
  bad.forEach((v,i)=>{if(v){const px=x.getPixelForValue(i);ctx.fillRect(px-w/2,a.top,w,a.bottom-a.top)}});ctx.restore();}};
Chart.register(shade);
const charts={}, cache={}, picked={}; let playT=null, paused=false;
function mk(id,ds,y={}){return new Chart(document.getElementById(id),{type:'line',data:{labels:[],datasets:ds},
 options:{animation:false,responsive:true,plugins:{legend:{labels:{color:'#c9d4de',boxWidth:12,font:{size:13}}}},
 scales:{x:{title:{display:true,text:'minute',color:'#8b98a5'},ticks:{color:'#8b98a5',maxTicksLimit:13},grid:{color:'#222b34'}},
         y:{beginAtZero:true,ticks:{color:'#8b98a5'},grid:{color:'#222b34'},...y}}}})}
function setup(id){const el=document.getElementById(id);
 el.innerHTML=`<h2></h2><div class="sub"></div><div class="story"></div><div class="kpis"></div>
 <div class="ct">Traffic and GPU capacity (thousand tokens per minute)</div><canvas id="${id}l"></canvas>
 <div class="ct">How long users wait for the first word (95th percentile, seconds)</div><canvas id="${id}t"></canvas>
 ${FULL?`<div class="ct">GPUs</div><canvas id="${id}r"></canvas>`:''}`;
 charts[id]={l:mk(id+'l',[
   {label:'traffic',borderColor:'#e8a33d',backgroundColor:'rgba(232,163,61,0.15)',fill:true,pointRadius:0,data:[]},
   {label:'capacity of ready GPUs',borderColor:'#3fb68b',borderWidth:3,stepped:true,pointRadius:0,data:[]},
   {label:'incl. GPUs still starting',borderColor:'#3fb68b',borderDash:[4,4],stepped:true,pointRadius:0,data:[]},
   {label:'forecast, 3 min ahead',borderColor:'#6aa9ff',borderDash:[6,4],pointRadius:0,data:[]}]),
  t:mk(id+'t',[{label:'user wait (p95)',borderColor:'#ef5f5f',borderWidth:2.5,pointRadius:2,data:[]},
   {label:'target: 2 s',borderColor:'#c9d4de',borderDash:[6,4],pointRadius:0,data:[]}],{suggestedMax:4}),
  r:FULL?mk(id+'r',[{label:'ready',borderColor:'#3fb68b',stepped:true,pointRadius:0,data:[]},
   {label:'starting',borderColor:'#e8a33d',stepped:true,pointRadius:0,data:[]},
   {label:'requested',borderColor:'#8b98a5',borderDash:[3,3],stepped:true,pointRadius:0,data:[]}]):null}}
function draw(id,run,upto){const c=charts[id],el=document.getElementById(id);if(!run||!run.minutes)return;
 const all=run.minutes, m=all.slice(0,upto==null?all.length:upto), n=m.length, slo=run.slo_ttft||2;
 const nm=NAMES[run.policy]||[run.policy,''];
 el.querySelector('h2').textContent=nm[0]; el.querySelector('.sub').textContent=nm[1]+' · '+run.tag;
 // finished runs carry wait/late per minute; live runs record minute i's wait one minute later (prev_min_*)
 const wait=m.map((x,i)=>x.wait!==undefined?x.wait:(i+1<n?m[i+1].prev_min_p95_ttft:null)),
       late=m.map((x,i)=>x.late!==undefined?x.late:(i+1<n?(m[i+1].prev_min_late??null):null));
 const bad=wait.map(w=>w!=null&&w>slo);
 const ask=m.findIndex(x=>x.desired>=2), rdy=m.findIndex(x=>x.ready>=2);
 let story='';
 if(ask>=0){story=`Asked for a 2nd GPU at <b>minute ${ask}</b>`+(rdy>=0?`, serving from <b>minute ${rdy}</b>`:' — still starting…');
   const before=bad.slice(0,rdy>=0?rdy:n).some(x=>x);
   if(rdy>=0)story+=before?` → users <b class="bad">waited too long</b> until it was ready.`:` → <b class="good">ready before traffic needed it</b>.`;}
 else story='One GPU so far.';
 el.querySelector('.story').innerHTML=story;
 const lateN=late.filter(x=>x!=null).reduce((s,x)=>s+x,0), hasLate=late.some(x=>x!=null);
 const w=wait.filter(x=>x!=null), worst=w.length?Math.max(...w):null, gpuMin=m.reduce((s,x)=>s+x.ready+x.starting,0);
 el.querySelector('.kpis').innerHTML=
  `<div class="kpi ${hasLate&&lateN>3?'bad':'good'}"><b>${hasLate?lateN:bad.filter(x=>x).length}</b><span>${hasLate?'late responses (&gt; 2 s)':'minutes over target'}</span></div>
   <div class="kpi ${worst>slo?'bad':'good'}"><b>${worst==null?'–':worst.toFixed(1)+' s'}</b><span>worst wait (p95)</span></div>
   <div class="kpi"><b>${gpuMin}</b><span>GPU-minutes used</span></div>
   <div class="kpi"><b>${n}/${run.minutes_total}</b><span>minutes</span></div>`;
 const lab=m.map(x=>x.minute), k=v=>v==null?null:v/1e3;
 const put=(ch,arrs)=>{if(!ch)return;ch.data.labels=lab;arrs.forEach((a,i)=>ch.data.datasets[i].data=a);ch.$bad=bad;ch.update()};
 put(c.l,[m.map(x=>k(x.issued_tok)),m.map(x=>k(x.capacity_tok)),m.map(x=>k(x.capacity_tok/Math.max(1,x.ready)*(x.ready+x.starting))),
          m.map(x=>k(x.forecast_tok_h))]);
 put(c.t,[wait,m.map(()=>slo)]); put(c.r,[m.map(x=>x.ready),m.map(x=>x.starting),m.map(x=>x.desired)]);}
async function load(tag){if(!tag)return null;const r=await fetch('api/run/'+encodeURIComponent(tag));return r.ok?r.json():null}
async function refresh(){const runs=await (await fetch('api/runs')).json();
 for(const s of ['a','b']){const sel=document.getElementById(s),cur=sel.value;
  sel.innerHTML=runs.map(r=>`<option ${r===cur?'selected':''}>${r}</option>`).join('');
  const want=Q.get(s);
  if(want&&runs.includes(want)&&!picked[s])sel.value=want;   // URL choice wins until the user picks another run
  else if(!cur&&runs.length)sel.value=runs[s==='a'?0:Math.min(1,runs.length-1)];}
 if(playT)return;
 for(const [s,id] of [['a','colA'],['b','colB']]){cache[id]=await load(document.getElementById(s).value);draw(id,cache[id]);}
 const r=cache.colA||cache.colB; document.getElementById('clock').textContent=r&&r.minutes?`minute ${r.minutes.length}/${r.minutes_total}`:'';}
async function play(){for(const [s,id] of [['a','colA'],['b','colB']])cache[id]=await load(document.getElementById(s).value);
 const N=Math.max(...['colA','colB'].map(id=>cache[id]?cache[id].minutes.length:0)); let u=1;
 clearInterval(playT); paused=false; playT=setInterval(()=>{if(paused)return;draw('colA',cache.colA,u);draw('colB',cache.colB,u);
  document.getElementById('clock').textContent=`replay of recorded run · minute ${Math.min(u,N)}/${N}`;
  if(++u>N+1){clearInterval(playT);playT=null}},1000/SPEED);}
document.getElementById('play').onclick=play;
document.addEventListener('keydown',e=>{if(e.code==='Space'&&playT){e.preventDefault();paused=!paused;
  document.getElementById('clock').textContent+=paused?'  ⏸ paused (space)':''}});   // space pauses the replay
for(const s of ['a','b'])document.getElementById(s).onchange=()=>{picked[s]=true;clearInterval(playT);playT=null;refresh()};
setup('colA');setup('colB');refresh().then(()=>{if(Q.get('play')==='1')play()});setInterval(refresh,1500);
</script></body></html>"""


def build(dirs):
    app = FastAPI()

    def find(name):
        for d in dirs:
            f = os.path.join(d, name)
            if os.path.exists(f):
                return f
        return None

    @app.get("/", response_class=HTMLResponse)
    def index():
        return PAGE

    @app.get("/static/chart.umd.min.js")
    def chartjs():
        return FileResponse(os.path.join(STATIC, "chart.umd.min.js"), media_type="application/javascript")

    @app.get("/api/runs")
    def runs():
        fs = sorted((f for d in dirs for f in glob.glob(os.path.join(d, "live_*.json"))), key=os.path.getmtime, reverse=True)
        return list(dict.fromkeys(os.path.basename(f)[5:-5] for f in fs))

    @app.get("/api/run/{tag}")
    def run(tag: str):
        f = find(f"live_{os.path.basename(tag)}.json")
        if not f:
            return JSONResponse({}, 404)
        live = json.load(open(f))
        rep = find(f"replay_{os.path.basename(tag)}.json")
        ms = live.get("minutes", [])
        if rep and ms:   # finished run: per-minute wait and late count from the full request log (incl. last minute)
            slo = live.get("slo_ttft", 2.0)
            tt = {}
            for q in json.load(open(rep)).get("requests", []):
                if q.get("ok"):
                    tt.setdefault(q["minute"], []).append(q["ttft"])
            for m in ms:
                x = sorted(tt.get(m["minute"], []))
                m["wait"] = x[min(len(x) - 1, int(0.95 * len(x)))] if x else None
                m["late"] = sum(v > slo for v in x)
        return JSONResponse(live)

    return app


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dir", nargs="+", default=["out/serving"], help="one or more directories with live_*.json")
    p.add_argument("--port", type=int, default=8050)
    a = p.parse_args()
    uvicorn.run(build(a.dir), host="127.0.0.1", port=a.port, log_level="warning")
