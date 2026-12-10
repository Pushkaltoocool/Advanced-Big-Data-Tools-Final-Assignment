"""Policy comparison for forecast-driven autoscaling on any trace's test window.

At minute t a policy picks the replica count for minute t+h (h = forecast horizon = cold start).
Demand above capacity queues (fluid model) and drains later; a minute meets the SLO if nothing
is left queued at its end.

Policies
  reactive         ceil(load(t) * headroom / cap)            -- what a load-threshold autoscaler does
  predictive-mean  ceil(LSTM mean forecast * headroom / cap)
  predictive-q     ceil(LSTM q-quantile forecast / cap)      -- capacity forecast, no extra headroom
  hybrid           max(reactive, predictive-q)               -- forecast can only add capacity early
  oracle           ceil(load(t+h) / cap)                     -- lower bound

cap = per-replica tokens/min. With --profile it is read from a loadgen report (measured capacity
at SLO) and the trace is scaled so its test-window peak needs --peak-replicas replicas.

  python src/simulate_policies.py --dataset azure_code --horizon 3
"""
import argparse
import json
import os

import numpy as np
import pandas as pd


def run_policy(demand, replicas, cap, price):
    backlog, delays, met = 0.0, [], []
    for d, r in zip(demand, replicas):
        c = r * cap
        backlog = max(0.0, backlog + d - c)
        delays.append(backlog / (c / 60.0))
        met.append(backlog <= 1e-9)
    delays = np.array(delays)
    return {"slo_met_pct": 100 * float(np.mean(met)), "p99_delay_s": float(np.percentile(delays, 99)),
            "max_delay_s": float(delays.max()), "replica_hours": float(np.sum(replicas) / 60.0),
            "cost_usd": float(np.sum(replicas) / 60.0 * price), "mean_replicas": float(np.mean(replicas))}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="out/local")
    p.add_argument("--dataset", default="azure_code")
    p.add_argument("--horizon", type=int, default=3)
    p.add_argument("--quantile", type=int, default=90)
    p.add_argument("--headroom", type=float, default=1.2)
    p.add_argument("--peak-replicas", type=float, default=12, help="replicas the scaled test-window peak needs")
    p.add_argument("--cap", type=float, default=None, help="per-replica tokens/min (default: from --profile or 1.0)")
    p.add_argument("--profile", default=None, help="loadgen profile JSON (measured capacity at SLO)")
    p.add_argument("--price", type=float, default=1.237, help="USD per replica-hour")
    a = p.parse_args()

    suf = "" if a.horizon == 3 else f"_h{a.horizon}"
    mean = pd.read_csv(f"{a.out}/preds_{a.dataset}_lstm{suf}.csv").sort_values("b").reset_index(drop=True)
    qp = pd.read_csv(f"{a.out}/preds_{a.dataset}_lstm_q{a.quantile}{suf}.csv").set_index("b").reindex(mean.b)
    assert np.allclose(qp.label.to_numpy(), mean.label.to_numpy())

    cap = a.cap or 1.0
    if a.profile:
        cap = json.load(open(a.profile))["capacity_tok_per_min_at_slo"]
    # scale the trace so the window peak needs peak_replicas replicas of this capacity
    scale = a.peak_replicas * cap / mean.label.max()
    demand, now = mean.label.to_numpy() * scale, mean.tok.to_numpy() * scale
    fm, fq = np.maximum(mean.prediction.to_numpy(), 0) * scale, np.maximum(qp.prediction.to_numpy(), 0) * scale
    ceil = lambda x: np.maximum(1, np.ceil(x / cap))
    pols = {"reactive": ceil(now * a.headroom),
            "predictive (LSTM mean)": ceil(fm * a.headroom),
            f"predictive (LSTM q{a.quantile})": ceil(fq),
            f"hybrid max(reactive, q{a.quantile})": np.maximum(ceil(now * a.headroom), ceil(fq)),
            "oracle": ceil(demand)}
    rows = [{"policy": k, **run_policy(demand, v, cap, a.price)} for k, v in pols.items()]
    res = {"dataset": a.dataset, "horizon_min": a.horizon, "cap_tok_per_min": cap, "trace_scale": scale,
           "peak_replicas": a.peak_replicas, "headroom": a.headroom, "price": a.price,
           "test_minutes": len(demand), "policies": rows}
    print(f"{a.dataset} h={a.horizon} cap={cap:,.0f} tok/min scale={scale:.3g}")
    print(pd.DataFrame(rows).round(2).to_string(index=False))
    os.makedirs(a.out, exist_ok=True)
    with open(f"{a.out}/policies_{a.dataset}_h{a.horizon}.json", "w") as fh:
        json.dump(res, fh, indent=2)


if __name__ == "__main__":
    main()
