"""Slide figures for the InferFlow progress review, styled to the deck's theme.

python src/figures/make_figures.py split|accuracy|forecast|scaling|simulation|all
"""
import glob
import json
import os
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BG, INK, MUTED, GRID = "#FCF1FC", "#13005D", "#6E6491", "#E6D9EE"
ACCENT, ACCENT2, LIGHT, PINK = "#5B3FD6", "#E0457B", "#EEC0FB", "#F7D6E6"
OUT = "figures"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.facecolor": BG,
                     "figure.facecolor": BG, "savefig.facecolor": BG, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8})


def series(ds="burstgpt", root="out/local"):
    s = pd.concat(pd.read_parquet(p) for p in glob.glob(f"{root}/series_res60/*.parquet"))
    return s[s.dataset == ds].sort_values("b").reset_index(drop=True)


def fig_split():
    s = series()
    day = (s.b - s.b.min()) / 1440
    daily = s.groupby(day.astype(int)).tok.mean() / 1000
    fig, ax = plt.subplots(figsize=(5.0, 3.25), dpi=220)
    n = daily.index.max() + 1
    cuts = [0, 0.70 * n, 0.85 * n, n]
    top = daily.max() * 1.22
    for (a, b), c, lab in zip(zip(cuts[:-1], cuts[1:]), [LIGHT, "#DCCFF7", PINK], ["train\n85 days", "val\n18 d", "test\n18 d"]):
        ax.axvspan(a, b, color=c, alpha=0.55, lw=0)
        ax.text((a + b) / 2, top * 0.985, lab, ha="center", va="top", fontsize=10.5, color=INK, fontweight="bold", linespacing=1.1)
    ax.plot(daily.index, daily.values, color=INK, lw=1.8)
    ax.set_xlim(0, n); ax.set_ylim(0, top)
    ax.set_xlabel("day of trace (daily mean)"); ax.set_ylabel("k tokens / min")
    m_tr = s.tok[day < cuts[1]].mean() / 1000; m_te = s.tok[day >= cuts[2]].mean() / 1000
    ax.text((cuts[2] + cuts[3]) / 2, top * 0.62, f"mean\n{m_te:.1f}k\nvs. {m_tr:.1f}k\nin train", ha="center",
            va="center", fontsize=9.5, color=INK, linespacing=1.15)
    ax.grid(axis="x", visible=False)
    fig.tight_layout()
    fig.savefig(f"{OUT}/split.png")
    print("split", m_tr, m_te)


def load_results():
    """Accuracy rows: EMR accuracy run (all MLlib variants) + local LSTM."""
    rep = sorted(glob.glob("out/emr/acc/report_*/part-00000"))
    rows = json.load(open(rep[-1]))["results"] if rep else []
    for f in glob.glob("out/local/lstm_*_h3.json"):
        rows.append(json.load(open(f)))
    df = pd.DataFrame(rows)
    df["name"] = df.apply(lambda r: {"persistence": "Persistence", "seasonal_naive": "Seasonal naive"}.get(r.model, r.model)
                          + (" (log)" if "log target" in str(r.features) and r.model != "LSTM" else "")
                          + (" req-only" if r.features == "request-only" else ""), axis=1)
    return df


def fig_accuracy():
    df = load_results()
    order = ["Persistence", "Seasonal naive", "Linear Regression", "Random Forest", "GBT", "GBT req-only",
             "Linear Regression (log)", "Random Forest (log)", "GBT (log)", "LSTM"]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.3), dpi=200, sharey=True)
    for ax, ds, title in zip(axes, ["burstgpt", "azure_code"], ["BurstGPT (18-day test)", "Azure code (1-day test)"]):
        d = df[df.dataset == ds].set_index("name")
        base = d.loc["Persistence", "mae"]
        names = [n for n in order if n in d.index and n != "Persistence"][::-1]
        vals = [(d.loc[n, "mae"] / base - 1) * 100 for n in names]
        best = min(vals)
        cols = [ACCENT if v == best else ("#B9AEE0" if v < 0 else "#D8CFE3") for v in vals]
        ax.barh(names, vals, color=cols, height=0.62)
        ax.axvline(0, color=INK, lw=1.2)
        for i, v in enumerate(vals):
            ax.text(v + (1.5 if v >= 0 else -1.5), i, f"{v:+.0f}%", va="center", ha="left" if v >= 0 else "right",
                    fontsize=10, color=INK, fontweight="bold" if v == best else "normal")
        lo, hi = min(vals + [0]), max(vals + [0])
        ax.set_xlim(lo - 14, hi + 14)
        ax.set_title(title, fontsize=12.5, color=INK, loc="left", fontweight="bold")
        ax.set_xlabel("MAE vs. persistence (lower is better)")
        ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(f"{OUT}/accuracy.png")


def fig_forecast():
    """One test day: actual vs. best MLlib model vs. LSTM vs. persistence."""
    act = pd.read_csv("out/local/preds_burstgpt_lstm.csv")
    gbt = pd.read_csv(glob.glob("out/emr/acc/preds_burstgpt_gbt_log/*.csv")[0]).set_index("b").prediction
    act["gbt"] = act.b.map(gbt)
    act["t"] = act.b + 3                      # label is the bucket 3 minutes ahead
    day = (act.t - act.t.min()) // 1440
    pick = act.groupby(day).label.max().idxmax()   # the test day with the largest spike
    d = act[day == pick].sort_values("t").copy()
    peak = d.loc[d.label.idxmax(), "t"]
    d = d[(d.t >= peak - 150) & (d.t <= peak + 90)]
    hrs = (d.t - peak) / 60
    fig, ax = plt.subplots(figsize=(6.2, 3.6), dpi=200)
    ax.plot(hrs, d.label / 1000, color="#B8AECB", lw=1.1, label="actual")
    ax.plot(hrs, d.gbt / 1000, color=ACCENT, lw=1.6, label="GBT (log), MLlib")
    ax.plot(hrs, d.prediction / 1000, color=ACCENT2, lw=1.6, label="LSTM")
    ax.set_xlabel("hours from the largest test-window spike"); ax.set_ylabel("k tokens / min")
    ax.set_xlim(hrs.min(), hrs.max())
    ax.legend(frameon=False, fontsize=10, loc="upper left")
    ax.grid(axis="x", visible=False)
    fig.tight_layout()
    fig.savefig(f"{OUT}/forecast.png")


def emr_reports():
    rows = []
    for f in glob.glob("out/emr/w*/report_*/part-00000"):
        r = json.load(open(f))
        res = {x["model"] + ("|req" if x["features"] == "request-only" else ""): x for x in r["results"] if x["dataset"] == "burstgpt"}
        t = r["timings"]
        train = sum(x.get("train_s", 0) for x in r["results"])
        rows.append({"workers": r["workers"], "tag": r["tag"], "etl": t["etl_read_count_s"], "aggregate": t["aggregate_s"],
                     "features": t["featurize_s"], "train": train, "rows_per_s": t["etl_rows_per_s"],
                     "total": t["etl_read_count_s"] + t["aggregate_s"] + t["featurize_s"] + train,  # same definition for every run
                     "gbt_train": res.get("GBT", {}).get("train_s"), "gbt_infer_rps": res.get("GBT", {}).get("infer_rows_per_s")})
    return pd.DataFrame(rows)


def fig_scaling():
    df = emr_reports()
    med = df.groupby("workers").median(numeric_only=True)
    print(df.sort_values(["workers", "tag"]).to_string())
    print(med.to_string())
    med.to_csv("out/emr_scaling_median.csv")
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.0), dpi=200, gridspec_kw={"width_ratios": [1.35, 1]})
    ax = axes[0]
    stages = [("etl", "S3 scan + parse", INK), ("aggregate", "aggregate", "#7A6CC4"), ("features", "features", "#B9AEE0"),
              ("train", "MLlib training (12 models)", ACCENT2)]
    x = np.arange(len(med)); bottom = np.zeros(len(med))
    for k, lab, c in stages:
        v = med[k].to_numpy() / 60
        ax.bar(x, v, bottom=bottom, color=c, width=0.58, label=lab, edgecolor=BG, linewidth=1.5)
        bottom += v
    for i, tot in enumerate(bottom):
        ax.text(i, tot + 0.15, f"{tot:.1f} min", ha="center", fontsize=10.5, fontweight="bold")
    ax.set_xticks(x, [f"{w} worker{'s' if w > 1 else ''}" for w in med.index])
    ax.set_ylabel("median runtime, minutes"); ax.set_ylim(0, bottom.max() * 1.55)
    ax.legend(frameon=False, fontsize=9.5, loc="upper center", ncol=2)
    ax.grid(axis="x", visible=False)
    ax = axes[1]
    w = med.index.to_numpy()
    for k, lab, c in [("total", "end to end", INK), ("etl", "S3 scan", "#7A6CC4"), ("train", "MLlib training", ACCENT2)]:
        sp = med[k].iloc[0] / med[k].to_numpy()
        ax.plot(w, sp, "o-", color=c, lw=2, ms=7, label=lab)
    ax.plot(w, w, "--", color=MUTED, lw=1, label="ideal")
    ax.set_xticks(w); ax.set_xlabel("core workers (m5.xlarge)"); ax.set_ylabel("speed-up vs. 1 worker")
    ax.legend(frameon=False, fontsize=9.5)
    fig.tight_layout()
    fig.savefig(f"{OUT}/scaling.png")


def fig_simulation():
    sim = json.load(open("out/emr/acc/simulation.json"))
    df = pd.DataFrame(sim["policies"])
    df["label"] = df.policy.str.replace("predictive (", "predict: ", regex=False).str.replace(")", "", regex=False)         .str.replace("reactive (current load", "reactive (load now)", regex=False).str.replace("static (train p99", "static (train p99)", regex=False)
    df = df.iloc[::-1].reset_index(drop=True)
    col = [INK if not p.startswith("predictive") else "#B9AEE0" for p in df.policy]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.1), dpi=200, sharey=True)
    ax = axes[0]
    ax.barh(df.label, df.slo_met_pct, color=col, height=0.62)
    for i, v in enumerate(df.slo_met_pct):
        ax.text(v + 0.1, i, f"{v:.1f}%", va="center", fontsize=9.5)
    ax.set_xlim(90, 101.2); ax.set_xlabel("minutes with no queue, %")
    ax.grid(axis="y", visible=False)
    ax = axes[1]
    cap = df[~df.policy.str.startswith("static")].cost_usd.max() * 1.25
    ax.barh(df.label, np.minimum(df.cost_usd, cap), color=col, height=0.62)
    for i, v in enumerate(df.cost_usd):
        ax.text(min(v, cap) + 8, i, f"${v:,.0f}" + (" (off scale)" if v > cap else ""), va="center", fontsize=9.5)
    ax.set_xlim(400, cap * 1.25); ax.set_xlabel("GPU cost over 18 days, USD")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(f"{OUT}/simulation.png")


def fig_bigscale():
    """Speed-up from 1 to 4 workers vs. training-table size: per-minute, per-second, per-request."""
    rep = {}
    for f in glob.glob("out/emr/final/*/report_*/part-00000"):
        r = json.load(open(f)); rep[r["tag"]] = r
    med = emr_reports().groupby("workers").median(numeric_only=True)
    rows = [("per-minute series\n~0.19M training rows", med.loc[1, "total"] / med.loc[4, "total"], med.loc[1, "train"] / med.loc[4, "train"])]
    for task, lab in [("sec", "per-second series\n~21M rows"), ("req", "per-request model\n~38M training rows")]:
        a, b = rep[f"{task}_w1_r1"]["timings"], rep[f"{task}_w4_r1"]["timings"]
        rows.append((lab, a["total_s"] / b["total_s"], a["train_s"] / b["train_s"]))
    print(rows)
    fig, ax = plt.subplots(figsize=(8.6, 3.9), dpi=200)
    y = np.arange(len(rows))[::-1]
    ax.barh(y + 0.19, [r[1] for r in rows], height=0.36, color=INK, label="end to end")
    ax.barh(y - 0.19, [r[2] for r in rows], height=0.36, color=ACCENT2, label="MLlib training")
    for yi, r in zip(y, rows):
        for dy, v in [(0.19, r[1]), (-0.19, r[2])]:
            ax.text(v + 0.25, yi + dy, f"{v:.1f}×", va="center", fontsize=10.5, fontweight="bold")
    ax.axvline(4, color=MUTED, ls="--", lw=1.2)
    ax.text(4.1, y.max() + 0.55, "linear (4×)", color=MUTED, fontsize=9.5, va="center")
    ax.axvline(1, color=INK, lw=1)
    ax.set_yticks(y, [r[0] for r in rows]); ax.set_xlim(0, max(r[2] for r in rows) * 1.15)
    ax.set_xlabel("speed-up, 4 workers vs. 1 (m5.xlarge)")
    ax.legend(frameon=False, fontsize=10, loc="upper right")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(f"{OUT}/bigscale.png")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    which = sys.argv[1:] or ["all"]
    fns = {"split": fig_split, "accuracy": fig_accuracy, "forecast": fig_forecast, "scaling": fig_scaling,
           "simulation": fig_simulation, "bigscale": fig_bigscale}
    for k, f in fns.items():
        if "all" in which or k in which:
            f()
