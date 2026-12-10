"""Serving profiler for any OpenAI-compatible endpoint (vLLM, llama.cpp llama-server).

Closed-loop concurrency sweep: C clients each send one streaming /v1/completions request at a
time with a fixed prompt length and a fixed number of output tokens (ignore_eos), for D seconds.
Per request: TTFT (first streamed token), TPOT (mean time per later token), end-to-end latency.
Per level: request rate, output and total (prompt + output) tokens/s, latency percentiles.

The highest level whose p95 TTFT and p95 TPOT meet the SLO is the replica's usable capacity;
that number (tokens/min) replaces the simulator's assumed CAP.

  python src/serving/loadgen.py --url http://127.0.0.1:8080 --label laptop-cpu \
      --conc 1 2 4 --duration 60 --in-tok 512 --out-tok 128
"""
import argparse
import asyncio
import json
import os
import platform
import random
import time

import aiohttp
import numpy as np

WORDS = ("token load forecast replica cold start spark cluster stream batch latency request window "
         "minute second trace burst queue model weight memory cache prefill decode schedule").split()


def make_prompt(n_tok, rng):
    # ~1 token per short English word for Qwen's tokenizer; exact count is read back from usage
    return " ".join(rng.choice(WORDS) for _ in range(n_tok))


async def one_request(session, url, model, prompt, out_tok, timeout):
    body = {"prompt": prompt, "max_tokens": out_tok, "temperature": 0.0, "stream": True,
            "ignore_eos": True, "stream_options": {"include_usage": True}}
    if model:
        body["model"] = model
    t0 = time.perf_counter()
    stamps, usage, err = [], None, None
    try:
        async with session.post(f"{url}/v1/completions", json=body,
                                timeout=aiohttp.ClientTimeout(total=timeout)) as r:
            if r.status != 200:
                return {"ok": False, "err": f"HTTP {r.status}: {(await r.text())[:200]}", "t0": t0}
            async for raw in r.content:
                line = raw.decode().strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                ev = json.loads(data)
                if ev.get("usage"):
                    usage = ev["usage"]
                ch = ev.get("choices") or []
                if ch and ch[0].get("text"):
                    stamps.append(time.perf_counter())
    except Exception as e:  # timeouts, resets: counted as failures
        err = repr(e)
    t1 = time.perf_counter()
    if err or not stamps:
        return {"ok": False, "err": err or "no tokens", "t0": t0}
    n_out = (usage or {}).get("completion_tokens") or len(stamps)
    n_in = (usage or {}).get("prompt_tokens")
    ttft = stamps[0] - t0
    tpot = (stamps[-1] - stamps[0]) / max(1, n_out - 1)
    return {"ok": True, "t0": t0, "ttft": ttft, "tpot": tpot, "e2e": t1 - t0,
            "in_tok": n_in, "out_tok": n_out}


async def level(url, model, conc, duration, in_tok, out_tok, seed, timeout):
    rng = random.Random(seed)
    # unique prompts (random words + a unique id up front): no prefix-cache hits, as in the replay
    prompts = [f"[{seed}-{i}] " + make_prompt(in_tok, rng) for i in range(4096)]
    recs, stop_at = [], time.perf_counter() + duration
    conn = aiohttp.TCPConnector(limit=0)
    async with aiohttp.ClientSession(connector=conn) as s:
        async def client(i):
            k = i
            while time.perf_counter() < stop_at:
                recs.append(await one_request(s, url, model, prompts[k % len(prompts)], out_tok, timeout))
                k += conc
        t0 = time.perf_counter()
        await asyncio.gather(*(client(i) for i in range(conc)))
        wall = time.perf_counter() - t0
    ok = [r for r in recs if r["ok"]]
    pct = lambda xs, q: float(np.percentile(xs, q)) if xs else None
    out_sum = sum(r["out_tok"] for r in ok)
    in_sum = sum(r["in_tok"] or in_tok for r in ok)
    return {"concurrency": conc, "wall_s": wall, "n_ok": len(ok), "n_fail": len(recs) - len(ok),
            "req_per_s": len(ok) / wall, "out_tok_per_s": out_sum / wall,
            "total_tok_per_s": (out_sum + in_sum) / wall, "total_tok_per_min": 60 * (out_sum + in_sum) / wall,
            "ttft_p50": pct([r["ttft"] for r in ok], 50), "ttft_p95": pct([r["ttft"] for r in ok], 95),
            "tpot_p50": pct([r["tpot"] for r in ok], 50), "tpot_p95": pct([r["tpot"] for r in ok], 95),
            "e2e_p50": pct([r["e2e"] for r in ok], 50), "e2e_p95": pct([r["e2e"] for r in ok], 95),
            "mean_in_tok": in_sum / max(1, len(ok)), "errors": list({r.get("err") for r in recs if not r["ok"]})[:3]}


async def wait_ready(url, timeout=1800):
    t0 = time.perf_counter()
    async with aiohttp.ClientSession() as s:
        while time.perf_counter() - t0 < timeout:
            try:
                async with s.get(f"{url}/health", timeout=aiohttp.ClientTimeout(total=5)) as r:
                    if r.status == 200:
                        return time.perf_counter() - t0
            except Exception:
                pass
            await asyncio.sleep(1)
    raise TimeoutError(url)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--model", default=None, help="model name (vLLM needs it; llama-server ignores it)")
    p.add_argument("--label", required=True, help="hardware label, e.g. laptop-cpu, g6.xlarge-L4-vllm-fp8")
    p.add_argument("--conc", type=int, nargs="+", default=[1, 2, 4, 8, 16, 32])
    p.add_argument("--duration", type=float, default=60)
    p.add_argument("--in-tok", type=int, default=512)
    p.add_argument("--out-tok", type=int, default=128)
    p.add_argument("--warmup", type=int, default=2)
    p.add_argument("--timeout", type=float, default=600)
    p.add_argument("--slo-ttft", type=float, default=2.0, help="p95 TTFT target, seconds")
    p.add_argument("--slo-tpot", type=float, default=0.10, help="p95 TPOT target, seconds/token")
    p.add_argument("--hw", default="", help="free-text hardware description for the report")
    p.add_argument("--out", default="out/serving")
    a = p.parse_args()

    async def run():
        ready = await wait_ready(a.url)
        async with aiohttp.ClientSession() as s:
            for _ in range(a.warmup):
                await one_request(s, a.url, a.model, make_prompt(64, random.Random(0)), 16, a.timeout)
        levels = []
        for c in a.conc:
            lv = await level(a.url, a.model, c, a.duration, a.in_tok, a.out_tok, seed=c, timeout=a.timeout)
            lv["meets_slo"] = bool(lv["n_ok"] and lv["ttft_p95"] <= a.slo_ttft and lv["tpot_p95"] <= a.slo_tpot)
            levels.append(lv)
            print(f"[{a.label}] C={c:3d}  {lv['req_per_s']:.2f} req/s  {lv['out_tok_per_s']:.1f} out tok/s  "
                  f"{lv['total_tok_per_min']:,.0f} tok/min  TTFT p95 {lv['ttft_p95'] or float('nan'):.2f}s  "
                  f"TPOT p95 {1000 * (lv['tpot_p95'] or float('nan')):.0f}ms  fail {lv['n_fail']}  "
                  f"{'SLO ok' if lv['meets_slo'] else 'SLO miss'}", flush=True)
            if lv["n_ok"] == 0:
                break
        return ready, levels

    ready, levels = asyncio.run(run())
    good = [l for l in levels if l["meets_slo"]]
    rep = {"label": a.label, "hw": a.hw, "url": a.url, "model": a.model, "host": platform.node(),
           "in_tok": a.in_tok, "out_tok": a.out_tok, "duration_s": a.duration,
           "slo": {"ttft_p95_s": a.slo_ttft, "tpot_p95_s": a.slo_tpot},
           "capacity_tok_per_min_at_slo": max((l["total_tok_per_min"] for l in good), default=0.0),
           "capacity_concurrency": max((l["concurrency"] for l in good), default=0),
           "peak_tok_per_min": max(l["total_tok_per_min"] for l in levels),
           "levels": levels, "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
    os.makedirs(a.out, exist_ok=True)
    path = f"{a.out}/profile_{a.label}.json"
    with open(path, "w") as fh:
        json.dump(rep, fh, indent=2)
    print(f"capacity at SLO: {rep['capacity_tok_per_min_at_slo']:,.0f} tok/min (C={rep['capacity_concurrency']}) -> {path}")


if __name__ == "__main__":
    main()
