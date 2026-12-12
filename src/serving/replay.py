"""InferFlow closed loop: replay a real trace window against real LLM replicas while an
autoscaling policy starts and stops them.

Every trace minute (real time: --minute-s seconds, 60 for real runs) the controller
  1. issues that minute's requests (request count and mean prompt/output tokens from the
     Spark-built per-minute series, token volume scaled by --scale) at random times within the
     minute to the least-loaded ready replica, streaming, recording TTFT and latency;
  2. asks the policy how many replicas minute t+h needs (h = forecast horizon):
       reactive  ceil(load(t) * headroom / cap)
       lstm      ceil(q-quantile LSTM forecast(t+h) / cap), LSTM run online on the last L minutes
       hybrid    max(reactive, lstm)
  3. starts replicas (EC2 start-instances; ready when vLLM /health answers) or, after
     --cooldown minutes of lower demand, drains and stops surplus ones.
Cold start is therefore real: boot + container + weight load + warm-up of an actual GPU instance.

Backends
  ec2   --instances i-a,i-b,...  stopped GPU instances whose vLLM server starts at boot
  url   --urls http://..,..      always-on servers; "start" only adds them to the routing set
  fake  in-process FIFO servers with capacity --cap and cold start --fake-cold-s (dry runs)
  proc  --proc-cmd "<server cmd with {port} {gpu}>" --gpus 0,1   one server process per GPU on this host

  python src/serving/replay.py --policy hybrid --dataset azure_code --start-b 28597600 \
      --minutes 90 --backend ec2 --instances i-..,i-..,i-.. --cap 300000 --peak-replicas 3
"""
import argparse
import asyncio
import json
import math
import os
import random
import sys
import time

import aiohttp
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ----------------------------------------------------------------------------- forecaster
class OnlineLSTM:
    """Loads a model saved by lstm_forecast.py --save-model and forecasts from raw minute rows."""

    def __init__(self, path):
        import torch
        from lstm_forecast import Net
        ck = torch.load(path, weights_only=False)
        self.torch, self.ck = torch, ck
        self.net = Net(ck["d"])
        self.net.load_state_dict(ck["state"])
        self.net.eval()
        self.L, self.res, self.h = ck["lookback"], ck["res"], ck["horizon"]

    def forecast(self, hist):
        """hist: DataFrame with b, tok, req, in_tok, out_tok for the last >= L minutes."""
        h = hist.tail(self.L)
        X = np.log1p(h[["tok", "req", "in_tok", "out_tok"]].to_numpy(np.float32))
        sec = (h.b.to_numpy() * self.res) % 86400
        X = np.concatenate([X, np.sin(2 * np.pi * sec / 86400)[:, None], np.cos(2 * np.pi * sec / 86400)[:, None]], 1)
        X = ((X - self.ck["mu"]) / self.ck["sd"]).astype(np.float32)
        with self.torch.no_grad():
            z = float(self.net(self.torch.tensor(X[None]))[0])
        return max(0.0, math.expm1(z * self.ck["ys"] + self.ck["ym"]))


# ----------------------------------------------------------------------------- replicas
class Replica:
    def __init__(self, name):
        self.name, self.state, self.inflight = name, "off", 0   # off | starting | ready | draining
        self.t_start = self.t_ready = None
        self.events = []

    def log(self, ev, **kw):
        self.events.append({"t": time.time(), "ev": ev, **kw})


class FakeReplica(Replica):
    """Server with `lanes` parallel FIFO lanes (a batching engine serves several requests at once), each at
    cap/lanes tokens per minute; a request takes the lane that frees first; TTFT = queue wait + prefill."""

    def __init__(self, name, cap, cold_s, lanes=1):
        super().__init__(name)
        self.cap_per_s, self.cold_s = cap / 60.0 / lanes, cold_s
        self.lanes = [0.0] * lanes

    async def start(self):
        self.state, self.t_start = "starting", time.time(); self.log("start")
        await asyncio.sleep(self.cold_s)
        self.state, self.t_ready = "ready", time.time(); self.log("ready", cold_s=self.t_ready - self.t_start)

    async def stop(self):
        self.state = "off"; self.log("stop")

    async def request(self, session, in_tok, out_tok, timeout, t_arr=None):
        # t_arr: the request's scheduled arrival; queueing is computed on that schedule, so event-loop delays of a
        # busy laptop (amplified by compressed time) do not show up as user wait
        now = t_arr if t_arr is not None else time.time()
        i = min(range(len(self.lanes)), key=self.lanes.__getitem__)
        begin = max(now, self.lanes[i])
        prefill = in_tok / self.cap_per_s
        self.lanes[i] = end = begin + (in_tok + out_tok) / self.cap_per_s
        await asyncio.sleep(max(0.0, end - time.time()))
        return {"ok": True, "ttft": begin + prefill - now, "e2e": end - now, "out_tok": out_tok, "in_tok": in_tok}


class HttpReplica(Replica):
    def __init__(self, name, url=None, model=None):
        super().__init__(name)
        self.url, self.model = url, model

    async def wait_healthy(self, session, timeout=1200):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                async with session.get(f"{self.url}/health", timeout=aiohttp.ClientTimeout(total=3)) as r:
                    if r.status == 200:
                        return True
            except Exception:
                pass
            await asyncio.sleep(1)
        return False

    async def request(self, session, in_tok, out_tok, timeout):
        prompt = " ".join(random.choice(WORDS) for _ in range(in_tok))
        body = {"prompt": prompt, "max_tokens": out_tok, "temperature": 0.0, "stream": True, "ignore_eos": True}
        if self.model:
            body["model"] = self.model
        t0 = time.perf_counter(); first = None; n = 0
        try:
            async with session.post(f"{self.url}/v1/completions", json=body, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                if r.status != 200:
                    return {"ok": False, "err": f"HTTP {r.status}"}
                async for raw in r.content:
                    line = raw.decode().strip()
                    if line.startswith("data:") and line[5:].strip() != "[DONE]":
                        ev = json.loads(line[5:])
                        if ev.get("choices") and ev["choices"][0].get("text"):
                            n += 1
                            first = first or time.perf_counter()
        except Exception as e:
            return {"ok": False, "err": repr(e)[:120]}
        if first is None:
            return {"ok": False, "err": "no tokens"}
        return {"ok": True, "ttft": first - t0, "e2e": time.perf_counter() - t0, "out_tok": n, "in_tok": in_tok}


class UrlReplica(HttpReplica):
    async def start(self, session):
        self.state, self.t_start = "starting", time.time(); self.log("start")
        await self.wait_healthy(session)
        self.state, self.t_ready = "ready", time.time(); self.log("ready", cold_s=self.t_ready - self.t_start)

    async def stop(self):
        self.state = "off"; self.log("stop")


class Ec2Replica(HttpReplica):
    def __init__(self, name, instance_id, region, port, model):
        super().__init__(name, None, model)
        import boto3
        self.ec2, self.iid, self.port = boto3.client("ec2", region_name=region), instance_id, port

    async def start(self, session):
        self.state, self.t_start = "starting", time.time(); self.log("start")
        loop = asyncio.get_running_loop()
        from botocore.exceptions import ClientError
        while True:   # a just-stopped (spot) instance or a capacity shortage refuses the start: retry, it counts as cold start
            try:
                await loop.run_in_executor(None, lambda: self.ec2.start_instances(InstanceIds=[self.iid]))
                break
            except ClientError as e:
                code = e.response["Error"]["Code"]
                if code not in ("IncorrectSpotRequestState", "IncorrectInstanceState", "InsufficientInstanceCapacity"):
                    raise
                self.log("start_retry", code=code, since_start=time.time() - self.t_start)
                await asyncio.sleep(15)
        while True:   # wait for "running" + public IP
            d = await loop.run_in_executor(None, lambda: self.ec2.describe_instances(InstanceIds=[self.iid]))
            inst = d["Reservations"][0]["Instances"][0]
            if inst["State"]["Name"] == "running" and inst.get("PublicIpAddress"):
                break
            await asyncio.sleep(2)
        self.log("running", since_start=time.time() - self.t_start)
        self.url = f"http://{inst['PublicIpAddress']}:{self.port}"
        ok = await self.wait_healthy(session)
        self.state, self.t_ready = ("ready" if ok else "off"), time.time()
        self.log("ready" if ok else "failed", cold_s=self.t_ready - self.t_start)

    async def stop(self):
        self.state = "off"; self.log("stop")
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, lambda: self.ec2.stop_instances(InstanceIds=[self.iid]))


class ProcReplica(HttpReplica):
    """A model server process pinned to one GPU on this host (llama.cpp or vLLM). start = launch the
    process and wait for /health (real cold start: process + weight load + warm-up); stop = terminate."""

    def __init__(self, name, cmd, gpu, port, model, logdir, stop_cmd=""):
        super().__init__(name, f"http://127.0.0.1:{port}", model)
        self.cmd, self.gpu, self.port, self.logdir, self.proc = cmd, gpu, port, logdir, None
        self.stop_cmd = stop_cmd

    async def start(self, session):
        self.state, self.t_start = "starting", time.time(); self.log("start", gpu=self.gpu)
        env = dict(os.environ, HIP_VISIBLE_DEVICES=str(self.gpu), ROCR_VISIBLE_DEVICES=str(self.gpu),
                   CUDA_VISIBLE_DEVICES=str(self.gpu))
        cmd = self.cmd.format(port=self.port, gpu=self.gpu, name=self.name)
        fh = open(os.path.join(self.logdir, f"{self.name}_{int(self.t_start)}.log"), "w")
        self.proc = await asyncio.create_subprocess_shell(cmd, env=env, stdout=fh, stderr=asyncio.subprocess.STDOUT,
                                                          start_new_session=True)
        ok = await self.wait_healthy(session)
        self.state, self.t_ready = ("ready" if ok else "off"), time.time()
        self.log("ready" if ok else "failed", cold_s=self.t_ready - self.t_start)

    async def stop(self):
        self.state = "off"; self.log("stop")
        if self.stop_cmd:   # e.g. docker rm -f <container>: the container must leave the GPU
            p = await asyncio.create_subprocess_shell(self.stop_cmd.format(gpu=self.gpu, port=self.port, name=self.name),
                                                      stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await p.wait()
        if self.proc and self.proc.returncode is None:
            import signal
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
                await asyncio.wait_for(self.proc.wait(), 60)
            except (asyncio.TimeoutError, ProcessLookupError):
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        self.log("stopped")


WORDS = ("token load forecast replica cold start spark cluster stream batch latency request window "
         "minute second trace burst queue model weight memory cache prefill decode schedule").split()


# ----------------------------------------------------------------------------- controller
async def main_async(a):
    s = pd.concat(pd.read_parquet(p) for p in __import__("glob").glob(f"{a.series}/series_res60/*.parquet"))
    s = s[s.dataset == a.dataset].sort_values("b").reset_index(drop=True)
    i0 = int(s.index[s.b == a.start_b][0])
    win = s.iloc[i0:i0 + a.minutes].reset_index(drop=True)
    model = OnlineLSTM(a.model) if a.policy in ("lstm", "hybrid") else None
    h = model.h if model else a.horizon
    # trace tokens/min -> issued tokens/min, so the window peak needs --peak-replicas replicas
    scale = a.scale or a.peak_replicas * a.cap / max(1.0, win.tok.max())

    if a.backend == "fake":
        pool = [FakeReplica(f"r{i}", a.fake_speed * a.cap * 60.0 / a.minute_s, a.fake_cold_s, a.fake_lanes)
                for i in range(a.max_replicas)]  # cap per trace minute
    elif a.backend == "url":
        pool = [UrlReplica(f"r{i}", u, a.served_model) for i, u in enumerate(a.urls.split(","))]
    elif a.backend == "proc":
        os.makedirs(a.proc_logdir, exist_ok=True)
        pool = [ProcReplica(f"r{i}", a.proc_cmd, g, a.base_port + i, a.served_model, a.proc_logdir, a.proc_stop_cmd)
                for i, g in enumerate(a.gpus.split(","))]
    else:
        pool = [Ec2Replica(f"r{i}", iid, a.region, a.port, a.served_model) for i, iid in enumerate(a.instances.split(","))]

    reqs, minutes, tasks = [], [], set()
    run_t0 = time.time()
    tag = a.tag or f"{a.policy}_{a.dataset}_{a.start_b}"
    os.makedirs(a.out, exist_ok=True)
    live = f"{a.out}/live_{tag}.json"
    conn = aiohttp.TCPConnector(limit=0)
    async with aiohttp.ClientSession(connector=conn) as session:

        async def start(r):
            await (r.start() if isinstance(r, FakeReplica) else r.start(session))

        async def drain_stop(r):
            r.state = "draining"; r.log("drain")
            while r.inflight > 0:
                await asyncio.sleep(0.5)
            await r.stop()

        def spawn(coro):
            t = asyncio.create_task(coro); tasks.add(t); t.add_done_callback(tasks.discard)

        async def send(minute, in_tok, out_tok, delay):
            t_sched = time.time() + delay
            await asyncio.sleep(delay)
            ready = [r for r in pool if r.state == "ready"]
            t_send = time.time()
            no_replica = not ready
            if not ready:          # nothing serving: wait for the first replica (counts against TTFT)
                while not ready:
                    await asyncio.sleep(0.25)
                    ready = [r for r in pool if r.state == "ready"]
            r = min(ready, key=lambda x: x.inflight)
            t_pick = time.time()
            r.inflight += 1
            try:
                if a.backend == "fake":
                    t_arr = t_pick if no_replica else t_sched
                    res = await r.request(session, in_tok, out_tok, a.timeout, t_arr=t_arr)
                else:
                    res = await r.request(session, in_tok, out_tok, a.timeout)
            finally:
                r.inflight -= 1
            if a.backend == "fake":   # simulated queue: only the time with no ready replica adds to it, not event-loop jitter
                waited = (t_pick - t_sched) if no_replica else 0.0
            else:
                waited = time.time() - t_send - res.get("e2e", 0) if res.get("ok") else 0
            ttft = (res.get("ttft") or 0) + max(0.0, waited)
            if a.backend == "fake":   # compressed time (--minute-s < 60): report trace seconds, comparable to the SLO
                ttft *= 60.0 / a.minute_s
            reqs.append({"minute": minute, "t": t_send - run_t0, "replica": r.name, "in_tok": in_tok,
                         "out_tok": out_tok, **res, "ttft": ttft})

        # warm start: min_replicas ready before the clock starts (steady state, as in production)
        n0 = max(a.min_replicas, math.ceil(win.tok.iloc[0] * scale * a.headroom / a.cap))
        await asyncio.gather(*(start(r) for r in pool[:min(n0, len(pool))]))
        if a.start_at:   # several runs side by side (demo): start the trace clock together
            await asyncio.sleep(max(0.0, a.start_at - time.time()))
        low_streak = 0
        hist = s.iloc[max(0, i0 - 120):i0].copy()
        for t in range(len(win)):
            row = win.iloc[t]
            tick0 = time.time()
            # 1. this minute's load
            n_req = int(row.req)
            tok_issued = row.tok * scale
            if n_req > 0 and tok_issued > 0:
                in_m, out_m = row.in_tok / n_req, row.out_tok / n_req
                # keep the per-request shape, change the request count to hit the scaled volume
                k = max(1, int(round(tok_issued / max(1.0, in_m + out_m))))
                fin, fout = min(a.max_in, max(1, int(in_m))), min(a.max_out, max(1, int(out_m)))
                for _ in range(k):
                    spawn(send(t, fin, fout, random.random() * a.minute_s))
            # 2. policy for minute t+h
            hist = pd.concat([hist, win.iloc[[t]]])
            react = max(1, math.ceil(row.tok * scale * a.headroom / a.cap))
            fc = model.forecast(hist) if model else None
            pred = max(1, math.ceil(fc * scale / a.cap)) if fc is not None else None
            desired = {"reactive": react, "lstm": pred, "hybrid": max(react, pred or 1)}[a.policy]
            desired = int(min(max(desired, a.min_replicas), len(pool)))
            active = [r for r in pool if r.state in ("ready", "starting")]
            if desired > len(active):
                low_streak = 0
                for r in [r for r in pool if r.state == "off"][:desired - len(active)]:
                    spawn(start(r))
            elif desired < len(active):
                low_streak += 1
                if low_streak >= a.cooldown:
                    ready = sorted([r for r in active if r.state == "ready"], key=lambda x: x.inflight)
                    for r in ready[:len(active) - desired]:
                        spawn(drain_stop(r))
                    low_streak = 0
            else:
                low_streak = 0
            # 3. wait out the minute, then record it (requests of minute t may still be running)
            await asyncio.sleep(max(0.0, a.minute_s - (time.time() - tick0)))
            done = [q for q in reqs if q["minute"] == t - 1]
            ttfts = [q["ttft"] for q in done if q.get("ok")]
            minutes.append({"minute": t, "b": int(row.b), "trace_tok": float(row.tok), "issued_tok": float(tok_issued),
                            "forecast_tok_h": None if fc is None else fc * scale, "desired": desired,
                            "reactive": react, "lstm": pred,
                            "ready": sum(r.state == "ready" for r in pool),
                            "starting": sum(r.state == "starting" for r in pool),
                            "capacity_tok": a.cap * sum(r.state == "ready" for r in pool),
                            "prev_min_p95_ttft": float(np.percentile(ttfts, 95)) if ttfts else None,
                            "prev_min_n": len(done), "prev_min_late": sum(x > a.slo_ttft for x in ttfts),
                            "prev_min_fail": sum(not q.get("ok") for q in done)})
            with open(live + ".tmp", "w") as fh:
                json.dump({"tag": tag, "policy": a.policy, "horizon": h, "cap": a.cap, "slo_ttft": a.slo_ttft,
                           "minutes_total": len(win), "minute_s": a.minute_s, "minutes": minutes}, fh)
            os.replace(live + ".tmp", live)
            print(f"[{tag}] t={t:3d} load {tok_issued:9,.0f} tok/min  desired {desired}  ready {minutes[-1]['ready']} "
                  f"(+{minutes[-1]['starting']} starting)  p95 TTFT {minutes[-1]['prev_min_p95_ttft'] or 0:.2f}s", flush=True)

        # let in-flight requests finish, then stop everything
        deadline = time.time() + a.timeout
        while any(not tk.done() for tk in tasks if tk.get_coro().__name__ == "send") and time.time() < deadline:
            await asyncio.sleep(1)
        if a.stop_at_end:
            await asyncio.gather(*(r.stop() for r in pool if r.state != "off"), return_exceptions=True)

    ok = [q for q in reqs if q.get("ok")]
    tt = np.array([q["ttft"] for q in ok]) if ok else np.array([np.nan])
    rep_s = sum(sum(m["ready"] + m["starting"] for m in minutes[i:i + 1]) for i in range(len(minutes))) * a.minute_s
    cold = [e["cold_s"] for r in pool for e in r.events if e["ev"] == "ready" and "cold_s" in e]
    summary = {"tag": tag, "policy": a.policy, "dataset": a.dataset, "start_b": a.start_b, "minutes": len(win),
               "horizon": h, "cap_tok_per_min": a.cap, "trace_scale": scale, "headroom": a.headroom,
               "n_requests": len(reqs), "n_ok": len(ok), "n_fail": len(reqs) - len(ok),
               "ttft_p50": float(np.nanpercentile(tt, 50)), "ttft_p95": float(np.nanpercentile(tt, 95)),
               "ttft_p99": float(np.nanpercentile(tt, 99)),
               "slo_ttft_s": a.slo_ttft, "slo_attainment_pct": 100.0 * float(np.mean(tt <= a.slo_ttft)),
               "replica_minutes": rep_s / a.minute_s, "gpu_cost_usd": rep_s / 3600.0 * a.price * (60.0 / a.minute_s),
               "cold_starts_s": cold, "backend": a.backend}
    with open(f"{a.out}/replay_{tag}.json", "w") as fh:
        json.dump({"summary": summary, "minutes": minutes, "requests": reqs,
                   "replica_events": {r.name: r.events for r in pool}}, fh)
    print(json.dumps(summary, indent=2))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--policy", choices=["reactive", "lstm", "hybrid"], required=True)
    p.add_argument("--dataset", default="azure_code")
    p.add_argument("--start-b", type=int, required=True)
    p.add_argument("--minutes", type=int, default=60)
    p.add_argument("--series", default="out/local")
    p.add_argument("--model", default="out/local/model_azure_code_lstm_q90_h3.pt")
    p.add_argument("--horizon", type=int, default=3, help="used by reactive only (LSTM brings its own)")
    p.add_argument("--cap", type=float, required=True, help="measured tokens/min per replica at SLO")
    p.add_argument("--peak-replicas", type=float, default=3)
    p.add_argument("--scale", type=float, default=None)
    p.add_argument("--headroom", type=float, default=1.2)
    p.add_argument("--min-replicas", type=int, default=1)
    p.add_argument("--max-replicas", type=int, default=4)
    p.add_argument("--cooldown", type=int, default=5, help="minutes of lower demand before scaling in")
    p.add_argument("--minute-s", type=float, default=60.0, help="seconds per trace minute (60 = real time)")
    p.add_argument("--max-in", type=int, default=3072)
    p.add_argument("--max-out", type=int, default=512)
    p.add_argument("--timeout", type=float, default=300)
    p.add_argument("--slo-ttft", type=float, default=2.0)
    p.add_argument("--price", type=float, default=0.0, help="USD per replica-hour")
    p.add_argument("--backend", choices=["fake", "url", "ec2", "proc"], default="fake")
    p.add_argument("--fake-cold-s", type=float, default=180)
    p.add_argument("--fake-lanes", type=int, default=1, help="parallel requests per fake replica (batching)")
    p.add_argument("--fake-speed", type=float, default=1.0,
                   help="fake replica's raw throughput / --cap (a batching GPU serves more than its SLO capacity; "
                        "L4 vLLM: 232k vs 151k tok/min, 1.5)")
    p.add_argument("--urls", default="")
    p.add_argument("--instances", default="")
    p.add_argument("--region", default="ap-northeast-2")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--served-model", default=None)
    p.add_argument("--proc-cmd", default="", help="server command; {port}, {gpu}, {name} are substituted")
    p.add_argument("--proc-stop-cmd", default="", help="run before terminating a replica; {gpu} {port} {name}")
    p.add_argument("--gpus", default="0,1", help="proc backend: one replica per listed GPU")
    p.add_argument("--base-port", type=int, default=8100)
    p.add_argument("--proc-logdir", default="out/serving/replica_logs")
    p.add_argument("--stop-at-end", action="store_true")
    p.add_argument("--start-at", type=float, default=0.0, help="epoch seconds: start the trace clock then (demo)")
    p.add_argument("--tag", default=None)
    p.add_argument("--out", default="out/serving")
    asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    main()
