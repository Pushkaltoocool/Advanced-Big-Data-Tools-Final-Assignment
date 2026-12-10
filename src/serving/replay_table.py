"""Summarise closed-loop replay runs (out/serving/replay_<tag>.json) into one table.

Per run: requests, failures, p50/p95/p99 TTFT, share of requests with TTFT <= SLO, share of minutes whose p95 TTFT
<= SLO, replica-minutes (ready + starting), measured cold starts, first minute the policy asked for a 2nd replica,
and how often the requested replica count changed (decision changes; the cooldown absorbs most of them).

usage: python src/serving/replay_table.py [--dir out/serving] [--prefix r9700_vllm_]
writes <dir>/replay_table.csv and prints a markdown table.
"""
import argparse
import csv
import glob
import json
import os

import numpy as np


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dir", default="out/serving")
    p.add_argument("--prefix", default="r9700_vllm_")
    a = p.parse_args()
    rows = []
    for f in sorted(glob.glob(os.path.join(a.dir, f"replay_{a.prefix}*.json"))):
        d = json.load(open(f))
        s, m, reqs = d["summary"], d["minutes"], d["requests"]
        ok = [q["ttft"] for q in reqs if q.get("ok")]
        slo = s["slo_ttft_s"]
        p95m = [x["prev_min_p95_ttft"] for x in m if x["prev_min_p95_ttft"] is not None]
        want = [x["desired"] for x in m]
        rows.append({
            "run": s["tag"].replace(a.prefix, ""), "policy": s["policy"], "replicas_max": len(d["replica_events"]),
            "requests": s["n_requests"], "failed": s["n_fail"],
            "ttft_p50_s": round(float(np.percentile(ok, 50)), 2), "ttft_p95_s": round(float(np.percentile(ok, 95)), 2),
            "ttft_p99_s": round(float(np.percentile(ok, 99)), 2), "ttft_max_s": round(max(ok), 1),
            "requests_within_slo_pct": round(100 * float(np.mean(np.array(ok) <= slo)), 2),
            "minutes_p95_within_slo_pct": round(100 * float(np.mean(np.array(p95m) <= slo)), 1),
            "replica_minutes": s["replica_minutes"],
            "cold_starts_s": " / ".join(f"{c:.1f}" for c in s["cold_starts_s"]),
            "first_minute_wants_2": next((x["minute"] for x in m if x["desired"] >= 2), None),
            "decision_changes": sum(x != y for x, y in zip(want, want[1:])),
        })
    if not rows:
        raise SystemExit("no replay files")
    with open(os.path.join(a.dir, "replay_table.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    cols = list(rows[0])
    print("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols))
    for r in rows:
        print("| " + " | ".join(str(r[c]) for c in cols) + " |")


if __name__ == "__main__":
    main()
