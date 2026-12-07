"""Trace-driven autoscaling simulation on the BurstGPT test window.

At minute t a policy picks the replica count for minute t+h (h = forecast horizon = replica
cold-start time). Demand that exceeds capacity queues (fluid model) and drains later.

Policies
  static        fixed replicas = p99 of training-period demand
  reactive      scale on the load observed now (what a CPU/QPS autoscaler does)
  predictive-X  scale on model X's forecast for t+h
  oracle        perfect knowledge of t+h demand (cost lower bound, no headroom)

Assumptions (stated on the slide; replaced by measured GPU profiling for the final):
  CAP tokens/min per replica, HEADROOM multiplier, GPU price = g5.xlarge on-demand, Seoul.
"""
import argparse
import glob
import json

import numpy as np
import pandas as pd

PRICE = 1.237  # USD/h g5.xlarge on-demand, ap-northeast-2 (AWS Pricing API, Dec 2026)


def run_policy(demand, replicas, cap):
    backlog, delays, met = 0.0, [], []
    for d, r in zip(demand, replicas):
        c = r * cap
        work = backlog + d
        backlog = max(0.0, work - c)
        delays.append(backlog / (c / 60.0))      # seconds to drain what is left over
        met.append(backlog <= 1e-9)
    delays = np.array(delays)
    return {"slo_met_pct": 100 * float(np.mean(met)), "p99_delay_s": float(np.percentile(delays, 99)),
            "max_delay_s": float(delays.max()), "replica_hours": float(np.sum(replicas) / 60.0),
            "cost_usd": float(np.sum(replicas) / 60.0 * PRICE), "mean_replicas": float(np.mean(replicas))}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="out/local")
    p.add_argument("--cap", type=float, default=20000.0, help="tokens/min one replica serves (assumed ~330 tok/s; 60k leaves the quiet test window at 1 replica for every policy)")
    p.add_argument("--lstm", default="out/local/preds_burstgpt_lstm.csv")
    p.add_argument("--series", default="out/local")
    p.add_argument("--headroom", type=float, default=1.2)
    a = p.parse_args()

    def read(key):
        f = [a.lstm] if key == "lstm" else glob.glob(f"{a.out}/preds_burstgpt_{key}/*.csv")
        return pd.read_csv(f[0]).sort_values("b").reset_index(drop=True)

    base = read("gbt")
    series = pd.concat(pd.read_parquet(x) for x in glob.glob(f"{a.series}/series_res60/*.parquet"))
    series = series[series.dataset == "burstgpt"].sort_values("b")
    train_demand = series[series.b < series.b.min() + 0.70 * (series.b.max() - series.b.min())].tok
    cap = a.cap
    demand = base.label.to_numpy()

    pols = {"static (train p99)": np.full(len(demand), max(1, int(np.ceil(np.percentile(train_demand, 99) / cap)))),
            "reactive (current load)": np.maximum(1, np.ceil(base.tok.to_numpy() * a.headroom / cap)),
            "oracle": np.maximum(1, np.ceil(demand / cap))}
    names = {"lr_log": "LR log", "rf_log": "RF log", "gbt_log": "GBT log", "gbt": "GBT raw", "gbt_req": "GBT request-only", "lstm": "LSTM"}
    for k, n in names.items():
        try:
            d = read(k)
        except (IndexError, FileNotFoundError, OSError):
            continue
        d = d.set_index("b").reindex(base.b)          # align on bucket id
        assert np.allclose(d.label.to_numpy(), demand), k
        pols[f"predictive ({n})"] = np.maximum(1, np.ceil(np.maximum(d.prediction.to_numpy(), 0) * a.headroom / cap))

    rows = [{"policy": k, **run_policy(demand, v, cap)} for k, v in pols.items()]
    out = {"cap_tokens_per_min": cap, "headroom": a.headroom, "price_per_replica_h": PRICE,
           "test_minutes": int(len(demand)), "policies": rows}
    print(pd.DataFrame(rows).to_string(index=False))
    with open(f"{a.out}/simulation.json", "w") as fh:
        json.dump(out, fh, indent=2)


if __name__ == "__main__":
    main()
