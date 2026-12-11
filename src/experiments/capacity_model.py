"""Prefill/decode-aware capacity model from a measured grid of prompt and output lengths.

Token-aware autoscalers (and our simulator) treat replica capacity as one number in tokens/min, so a
prompt token and an output token count the same.  On a GPU they do not: prompt tokens are processed
in parallel (prefill), output tokens one step at a time (decode).  This script fits, from loadgen
profiles measured at the SLO for several (input, output) lengths,

    t(in, out) = c0 + a * in + b * out + d * in * out     replica-seconds per request at the SLO capacity

(the in*out term is decode attention over a long context: each output step reads the whole prompt's KV cache;
without it the fit is off by a median 34%)

(non-negative least squares on relative error, t = 60 / requests-per-minute-at-SLO), reports beta = b / a (one output token costs
beta prompt tokens), and applies it to the traces: required replicas per minute from the model versus
from the token-sum rule with a capacity measured at one fixed shape (512 in / 128 out, the usual profile).

  python src/experiments/capacity_model.py --grid out/aws_gpu/grid --ref out/serving/profile_g6.2xlarge-L4-vllm-fp8.json
"""
import argparse
import glob
import json
import os

import numpy as np
import pandas as pd


def load_grid(d):
    rows = []
    for f in sorted(glob.glob(f"{d}/profile_grid-in*-out*.json")):
        p = json.load(open(f))
        ok = [l for l in p["levels"] if l.get("meets_slo")]
        row = {"in_tok": p["in_tok"], "out_tok": p["out_tok"], "cap_tok_per_min": p["capacity_tok_per_min_at_slo"],
               "cap_conc": p.get("capacity_concurrency"), "file": os.path.basename(f)}
        if ok:
            best = max(ok, key=lambda l: l["total_tok_per_min"])
            row |= {"cap_req_per_min": 60 * best["req_per_s"], "mean_in_tok": best.get("mean_in_tok") or p["in_tok"],
                    "ttft_p95": best["ttft_p95"], "tpot_p95": best["tpot_p95"]}
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--grid", default="out/aws_gpu/grid")
    ap.add_argument("--ref", default="out/serving/profile_g6.2xlarge-L4-vllm-fp8.json",
                    help="profile at the usual fixed shape; its tokens/min capacity is the token-sum rule")
    ap.add_argument("--series", default="out/local/series_res60")
    ap.add_argument("--datasets", nargs="+", default=["azure_code", "azure_conv", "burstgpt"])
    ap.add_argument("--out", default="out/aws_gpu/capacity_model.json")
    ap.add_argument("--check", default="2549,22,151224",
                    help="in,out,measured tok/min of a profile outside the grid (the replay shape), plotted as a check")
    ap.add_argument("--figdir", default="figures")
    a = ap.parse_args()

    g = load_grid(a.grid)
    fit = g.dropna(subset=["cap_req_per_min"])
    t = 60.0 / fit.cap_req_per_min.to_numpy()                     # replica-seconds per request
    fi, fo = fit.mean_in_tok.to_numpy(), fit.out_tok.to_numpy()
    X = np.column_stack([np.ones(len(fit)), fi, fo, fi * fo])
    # relative-error weighting (shapes span 100x in t) and non-negative costs (a negative intercept is unphysical)
    from scipy.optimize import nnls
    coef, _ = nnls(X / t[:, None], np.ones_like(t))
    c0, ca, cb, cd = map(float, coef)
    pred = X @ coef
    r2 = 1 - np.sum((np.log(t) - np.log(pred)) ** 2) / np.sum((np.log(t) - np.log(t).mean()) ** 2)   # R^2 in log space
    fit = fit.assign(t_meas=t, t_model=pred, rel_err=(pred - t) / t)
    print(fit[["in_tok", "out_tok", "cap_tok_per_min", "cap_req_per_min", "t_meas", "t_model", "rel_err"]].round(4).to_string(index=False))
    print(f"\nt = {c0:.4f} + {ca * 1e3:.4f}e-3 * in + {cb * 1e3:.4f}e-3 * out + {cd * 1e6:.3f}e-6 * in*out  (log-space R^2 = {r2:.3f}, median |rel err| = {np.median(np.abs(fit.rel_err)):.0%}); "
          f"beta = b/a = {cb / ca:.1f} prompt tokens per output token")

    ref = json.load(open(a.ref))
    cap_ref = ref["capacity_tok_per_min_at_slo"]                 # token-sum capacity at 512/128
    s = pd.concat(pd.read_parquet(p) for p in glob.glob(f"{a.series}/*.parquet"))
    traces = []
    for ds in a.datasets:
        d = s[s.dataset == ds].sort_values("b").reset_index(drop=True)
        te = d.iloc[int(len(d) * 0.85):]
        need_tok = te.tok.to_numpy() / cap_ref                     # replicas, token-sum rule
        r = te.req.clip(lower=1)                                     # in*out from each minute's mean shape
        need_mod = (te.req * c0 + te.in_tok * ca + te.out_tok * cb + cd * te.in_tok * te.out_tok / r).to_numpy() / 60.0
        shape_in, shape_out = te.in_tok.sum() / te.req.sum(), te.out_tok.sum() / te.req.sum()
        cap_shape = (shape_in + shape_out) * 60.0 / (c0 + ca * shape_in + cb * shape_out + cd * shape_in * shape_out)
        traces.append({"dataset": ds, "mean_in_tok": shape_in, "mean_out_tok": shape_out,
                       "cap_tok_per_min_at_trace_shape": cap_shape, "cap_ratio_vs_ref": cap_shape / cap_ref,
                       "replicas_token_rule_mean": float(need_tok.mean()), "replicas_model_mean": float(need_mod.mean()),
                       "token_rule_over_model": float(need_tok.sum() / need_mod.sum())})
    tr = pd.DataFrame(traces)
    print(f"\ntoken-sum rule: {cap_ref:,.0f} tok/min per replica (measured at {ref['in_tok']}/{ref['out_tok']})")
    print(tr.round(3).to_string(index=False))
    res = {"model": {"c0_s": c0, "a_s_per_in_tok": ca, "b_s_per_out_tok": cb, "d_s_per_in_out_tok2": cd, "beta": cb / ca, "r2_log": float(r2), "median_abs_rel_err": float(np.median(np.abs(fit.rel_err)))},
           "grid": g.to_dict("records"), "fit": fit.to_dict("records"), "ref_profile": os.path.basename(a.ref),
           "cap_ref_tok_per_min": cap_ref, "traces": traces}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(res, open(a.out, "w"), indent=1, default=float)
    print(f"-> {a.out}")
    figure(g, (c0, ca, cb, cd), cap_ref, a.check, a.figdir)


def figure(g, coef, cap_ref, check, figdir):
    import sys
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "figures"))
    from final_figures import configure_style, COLORS
    configure_style()
    c0, ca, cb, cd = coef
    model = lambda i, o: (i + o) * 60.0 / (c0 + ca * i + cb * o + cd * i * o)
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    xs = np.geomspace(100, 5000, 100)
    for k, o in enumerate(sorted(g.out_tok.unique())):
        d = g[g.out_tok == o].sort_values("in_tok")
        ax.plot(d.mean_in_tok, d.cap_tok_per_min / 1e3, "o", ms=4, color=COLORS[k], label=f"{o} output tokens")
        ax.plot(xs, model(xs, o) / 1e3, "-", lw=1, color=COLORS[k], alpha=.7)
    ax.axhline(cap_ref / 1e3, color="#777777", ls="--", lw=1)
    ax.annotate("token-sum rule (512/128)", (900, cap_ref / 1e3), xytext=(0, 3), textcoords="offset points",
                fontsize=6, color="#555555")
    if check:
        i, o, m = map(float, check.split(","))
        ax.plot(i, m / 1e3, "*", ms=9, color="#000000", label=f"check {int(i)}/{int(o)} (model {model(i, o) / 1e3:.0f}k)")
    ax.set_xscale("log")
    ax.set_xlabel("Prompt tokens per request")
    ax.set_ylabel("L4 capacity at SLO (k tok/min)")
    ax.grid(alpha=.3)
    ax.legend(fontsize=6, frameon=False, loc="upper left", bbox_to_anchor=(0.0, 0.75))
    fig.tight_layout()
    os.makedirs(figdir, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(f"{figdir}/capacity_model.{ext}", dpi=300, bbox_inches="tight")
    print(f"figure -> {figdir}/capacity_model.png/.pdf")


if __name__ == "__main__":
    main()
