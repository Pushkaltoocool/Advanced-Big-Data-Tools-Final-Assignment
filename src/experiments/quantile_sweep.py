"""How cautious should a capacity forecast be?  Quantile sweep + SLO-driven choice of the quantile.

The paper's policies use the LSTM 0.9-quantile.  This script evaluates every quantile model found in
--dir (preds_<dataset>_lstm_q<Q>.csv, written by src/lstm_forecast.py --quantile Q/100) with exactly the
simulator of src/simulate_policies.py (same trace scaling, same fluid queue, same policies), and adds:

  * calibration  -- coverage = share of test minutes whose actual load <= the q-forecast (ideal: q)
  * selection    -- a leakage-free rule for choosing q from an SLO target T: the test window is split in
                    time; on the first half pick the smallest q whose hybrid policy reaches T% SLO
                    attainment, then report that q on the second half next to reactive and fixed q=0.9.

  python src/experiments/quantile_sweep.py --dir out/quantile_sweep
"""
import argparse
import glob
import os
import re
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from simulate_policies import run_policy  # noqa: E402


def load(d, ds):
    mean = pd.read_csv(f"{d}/preds_{ds}_lstm.csv").sort_values("b").reset_index(drop=True)
    qs = {}
    for f in glob.glob(f"{d}/preds_{ds}_lstm_q*.csv"):
        m = re.search(r"_lstm_q(\d+)\.csv$", f)
        if m:
            qp = pd.read_csv(f).set_index("b").reindex(mean.b)
            assert np.allclose(qp.label.to_numpy(), mean.label.to_numpy()), f
            qs[int(m.group(1))] = np.maximum(qp.prediction.to_numpy(), 0)
    return mean, dict(sorted(qs.items()))


def policies(mean, qs, a):
    """Replica counts per minute for every policy, scaled exactly as simulate_policies.py does."""
    cap = 1.0
    scale = a.peak_replicas * cap / mean.label.max()
    demand, now = mean.label.to_numpy() * scale, mean.tok.to_numpy() * scale
    ceil = lambda x: np.maximum(1, np.ceil(x / cap))
    pol = {("reactive", None): ceil(now * a.headroom),
           ("predictive (LSTM mean)", None): ceil(np.maximum(mean.prediction.to_numpy(), 0) * scale * a.headroom),
           ("oracle", None): ceil(demand)}
    for q, f in qs.items():
        pol[("predictive-q", q)] = ceil(f * scale)
        pol[("hybrid", q)] = np.maximum(pol[("reactive", None)], ceil(f * scale))
    return demand, cap, pol


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dir", default="out/quantile_sweep")
    p.add_argument("--outdir", default=None, help="where the CSVs go (default: --dir)")
    p.add_argument("--figdir", default="figures")
    p.add_argument("--datasets", nargs="+", default=["azure_code", "azure_conv", "burstgpt"])
    p.add_argument("--targets", nargs="+", type=float, default=[99.0, 99.5])
    p.add_argument("--peak-replicas", type=float, default=12)
    p.add_argument("--headroom", type=float, default=1.2)
    p.add_argument("--price", type=float, default=1.237)
    p.add_argument("--no-fig", action="store_true")
    a = p.parse_args()
    outdir = a.outdir or a.dir
    os.makedirs(outdir, exist_ok=True)

    rows, sel = [], []
    for ds in a.datasets:
        mean, qs = load(a.dir, ds)
        demand, cap, pol = policies(mean, qs, a)
        label = mean.label.to_numpy()
        base = run_policy(demand, pol[("reactive", None)], cap, a.price)["replica_hours"]
        for (name, q), r in pol.items():
            res = run_policy(demand, r, cap, a.price)
            cov = float(np.mean(label <= qs[q])) if q is not None else None
            rows.append({"dataset": ds, "policy": name, "q": q, "slo_attainment": res["slo_met_pct"],
                         "replica_hours": res["replica_hours"], "rel_cost": res["replica_hours"] / base,
                         "p99_delay_s": res["p99_delay_s"], "coverage": cov})
        # leakage-free choice of q: select on the first half of the test window, evaluate on the second
        h = len(demand) // 2
        def half(name, q, part):
            s = slice(0, h) if part == 0 else slice(h, None)
            return run_policy(demand[s], pol[(name, q)][s], cap, a.price)
        react2 = half("reactive", None, 1)
        for T in a.targets:
            ok = [q for q in qs if half("hybrid", q, 0)["slo_met_pct"] >= T]
            qsel = min(ok) if ok else max(qs)
            e = half("hybrid", qsel, 1)
            row = {"dataset": ds, "target": T, "q_selected": qsel, "met_on_selection_half": bool(ok),
                   "slo_eval": e["slo_met_pct"], "rel_cost_eval": e["replica_hours"] / react2["replica_hours"],
                   "reactive_slo_eval": react2["slo_met_pct"]}
            if 90 in qs:
                f = half("hybrid", 90, 1)
                row |= {"q90_slo_eval": f["slo_met_pct"], "q90_rel_cost_eval": f["replica_hours"] / react2["replica_hours"]}
            sel.append(row)

    df, sd = pd.DataFrame(rows), pd.DataFrame(sel)
    df.to_csv(f"{outdir}/quantile_sweep.csv", index=False)
    sd.to_csv(f"{outdir}/quantile_selection.csv", index=False)
    pd.set_option("display.width", 200)
    print(df.round(3).to_string(index=False))
    print()
    print(sd.round(3).to_string(index=False))
    if not a.no_fig:
        figure(df, a.figdir)


def figure(df, figdir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    try:
        from figures.final_figures import configure_style, COLORS  # type: ignore
    except Exception:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "figures"))
        from final_figures import configure_style, COLORS
    configure_style()
    names = {"azure_code": "(a) Azure code", "azure_conv": "(b) Azure conversation", "burstgpt": "(c) BurstGPT"}
    dss = [d for d in names if d in set(df.dataset)]
    fig, axes = plt.subplots(1, len(dss), figsize=(7.16, 2.35), squeeze=False)
    for ax, ds in zip(axes[0], dss):
        d = df[df.dataset == ds]
        for i, (name, lab) in enumerate([("hybrid", "hybrid max(reactive, q)"), ("predictive-q", "predictive q")]):
            s = d[d.policy == name].sort_values("q")
            ax.plot(100 * (s.rel_cost - 1), s.slo_attainment, marker="os"[i], ms=3.5, lw=1.2, color=COLORS[i], label=lab)
            if name == "predictive-q":   # its points are spread out; the hybrid's crowd near reactive
                for _, r in s.iterrows():
                    ax.annotate(f"q{r.q / 100:g}", (100 * (r.rel_cost - 1), r.slo_attainment), fontsize=6,
                                xytext=(4, -3), textcoords="offset points", color=COLORS[i])
            else:
                r = s.iloc[-1]
                ax.annotate(f"q{r.q / 100:g}", (100 * (r.rel_cost - 1), r.slo_attainment), fontsize=6,
                            xytext=(-6, 4), textcoords="offset points", color=COLORS[i])
        for name, m, c in [("reactive", "D", "#000000"), ("predictive (LSTM mean)", "v", COLORS[2]), ("oracle", "*", "#777777")]:
            r = d[d.policy == name].iloc[0]
            ax.plot(100 * (r.rel_cost - 1), r.slo_attainment, m, color=c, ms=5 if m != "*" else 7, ls="none",
                    label={"predictive (LSTM mean)": "predictive mean"}.get(name, name))
        ax.set_title(names[ds], fontsize=8)
        ax.set_xlabel("Cost vs. reactive (%)")
        ax.grid(alpha=.3)
    axes[0][0].set_ylabel("SLO attainment (%)")
    h, l = axes[0][0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=5, fontsize=7, frameon=False, bbox_to_anchor=(0.5, 1.04))
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    os.makedirs(figdir, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(f"{figdir}/quantile_sweep.{ext}", dpi=300, bbox_inches="tight")
    print(f"figure -> {figdir}/quantile_sweep.png/.pdf")


if __name__ == "__main__":
    main()
