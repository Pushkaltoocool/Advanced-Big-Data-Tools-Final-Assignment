"""One chart per scaling metric (T_p, N/T_p, S_p, E_p, resources & cost) for the slide deck.

Reads out/emr/perf_table.md (EMR runs, m5.xlarge) and writes figures/metric_*.png.
Run: python src/figures/metric_slides.py
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
NAVY, ORANGE, GREY, INK = "#2F455C", "#F2A365", "#A9A9A9", "#23272E"
plt.rcParams.update({"font.family": "Segoe UI", "font.size": 13, "axes.edgecolor": "#BBBBBB",
                     "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold",
                     "axes.titlesize": 14, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK})


def load():
    rows = {}
    for line in (ROOT / "out/emr/perf_table.md").read_text().splitlines()[2:]:
        c = [x.strip() for x in line.strip("|").split("|")]
        if len(c) < 16:
            continue
        f = lambda s: float(s) if s else None
        rows.setdefault(c[0], []).append(dict(p=int(c[1]), T=f(c[3]), Tsd=f(c[5]), thr=f(c[6]), S=f(c[7]),
                                              E=f(c[8]), usd=f(c[9]), work=f(c[10]), gc=f(c[11]),
                                              shuf=f(c[12]), spill=f(c[13]), cpu=f(c[15])))
    return rows["per-request"], rows["per-second"], rows["per-minute (49.4M)"]


REQ, SEC, MIN = load()
P = [r["p"] for r in REQ]
X = range(len(P))
W = 0.38
LAB = {"req": "Per-request task (38M training rows)", "sec": "Per-second task (21M buckets)"}


def bars(ax, key, fmt, scale=1.0, err=None):
    for k, (rows, col, off) in enumerate([(REQ, NAVY, -W / 2), (SEC, ORANGE, W / 2)]):
        v = [r[key] * scale for r in rows]
        e = [(r[err] or 0) * scale for r in rows] if err else None
        b = ax.bar([x + off for x in X], v, W, color=col, yerr=e, capsize=4, error_kw={"ecolor": INK, "lw": 1},
                   label=LAB["req" if k == 0 else "sec"])
        for rect, val in zip(b, v):
            ax.annotate(fmt(val), (rect.get_x() + rect.get_width() / 2, rect.get_height()), ha="center",
                        va="bottom", fontsize=11.5, xytext=(0, 3), textcoords="offset points", color=INK)
    ax.set_xticks(list(X), [f"{p}" for p in P])
    ax.set_xlabel("Core workers p (m5.xlarge)")


def save(fig, name):
    fig.savefig(ROOT / f"figures/metric_{name}.png", dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_time():
    fig, ax = plt.subplots(figsize=(11.4, 4.6))
    bars(ax, "T", lambda v: f"{v:,.0f}" if v >= 100 else f"{v:.1f}", 1 / 60, "Tsd")
    ax.set_ylabel("End-to-end time T_p (min)")
    ax.legend(frameon=False, loc="upper right")
    save(fig, "time")


def fig_throughput():
    fig, ax = plt.subplots(figsize=(11.4, 4.6))
    bars(ax, "thr", lambda v: f"{v:.1f}k", 1 / 1000)
    ax.set_ylabel("Throughput N / T_p (k rows/s)")
    ax.legend(frameon=False, loc="upper left")
    save(fig, "throughput")


def fig_speedup():
    fig, ax = plt.subplots(figsize=(11.4, 4.6))
    ax.plot(P, P, "--", color=GREY, lw=1.5, label="Ideal (S_p = p)")
    for rows, col, lab in [(REQ, NAVY, LAB["req"]), (SEC, ORANGE, LAB["sec"])]:
        ax.plot(P, [r["S"] for r in rows], "o-", color=col, lw=2.5, ms=7, label=lab)
        for r in rows:
            if r["p"] == 1 and col == ORANGE:
                continue
            up = col == NAVY
            ax.annotate(f"{r['S']:.2f}", (r["p"], r["S"]), xytext=(0, 8) if up else (0, 9),
                        textcoords="offset points", ha="center", fontsize=11.5, color=col)
    pm = [r["p"] for r in MIN]
    ax.plot(pm, [r["S"] for r in MIN], "s:", color=INK, lw=1.5, ms=6, label="Per-minute task (49.4M rows)")
    for r in MIN[1:]:
        ax.annotate(f"{r['S']:.2f}", (r["p"], r["S"]), xytext=(0, -17), textcoords="offset points",
                    ha="center", fontsize=10.5, color=INK)
    ax.set_xlabel("Core workers p (m5.xlarge)")
    ax.set_ylabel("Speedup S_p = T_1 / T_p")
    ax.set_xticks(range(1, 7))
    ax.legend(frameon=False, loc="upper left")
    save(fig, "speedup")


def fig_efficiency():
    fig, ax = plt.subplots(figsize=(11.4, 4.6))
    bars(ax, "E", lambda v: f"{v:.2f}")
    ax.axhline(1.0, color=GREY, ls="--", lw=1.5, label="E = 1 (linear scaling)")
    ax.set_ylabel("Efficiency E_p = S_p / p")
    ax.set_ylim(0, 4.0)
    ax.legend(frameon=False, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.13), fontsize=12)
    save(fig, "efficiency")


def fig_resources():
    fig, axs = plt.subplots(2, 3, figsize=(11.4, 5.2))
    panels = [("usd", "Cost per run (USD)", lambda v: f"{v:.2f}"),
              ("work", "Executor time (k s)", lambda v: f"{v:.1f}"),
              ("cpu", "Core CPU utilisation, avg (%)", lambda v: f"{v:.0f}"),
              ("gc", "JVM GC share of executor time (%)", lambda v: f"{v:.0f}"),
              ("spill", "Disk spill (GB)", lambda v: f"{v:.1f}"),
              ("shuf", "Shuffle write (GB)", lambda v: f"{v:.1f}")]
    for ax, (key, title, fmt) in zip(axs.flat, panels):
        for rows, col, off in [(REQ, NAVY, -W / 2), (SEC, ORANGE, W / 2)]:
            v = [r[key] for r in rows]
            b = ax.bar([x + off for x in X], v, W, color=col)
            for rect, val in zip(b, v):
                ax.annotate(fmt(val), (rect.get_x() + rect.get_width() / 2, rect.get_height()), ha="center",
                            va="bottom", fontsize=8.5, xytext=(0, 2), textcoords="offset points", color=INK)
        ax.set_title(title, fontsize=12, loc="left")
        ax.set_xticks(list(X), [str(p) for p in P], fontsize=10)
        ax.tick_params(axis="y", labelsize=9)
        ax.margins(y=0.18)
    axs[1, 1].set_xlabel("Core workers p")
    handles = [plt.Rectangle((0, 0), 1, 1, color=NAVY), plt.Rectangle((0, 0), 1, 1, color=ORANGE)]
    fig.legend(handles, [LAB["req"], LAB["sec"]], loc="upper center", ncol=2, frameon=False,
               bbox_to_anchor=(0.5, 1.04))
    fig.tight_layout()
    save(fig, "resources")


if __name__ == "__main__":
    for f in (fig_time, fig_throughput, fig_speedup, fig_efficiency, fig_resources):
        f()
    print("wrote figures/metric_{time,throughput,speedup,efficiency,resources}.png")
