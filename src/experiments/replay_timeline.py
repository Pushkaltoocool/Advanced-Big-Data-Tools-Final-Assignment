"""Per-minute timeline of two closed-loop replays (e.g. reactive vs hybrid on AWS L4 VMs).

Top: issued load and ready capacity (replicas x measured capacity) for each policy.
Bottom: p95 TTFT per minute against the SLO.

  python src/experiments/replay_timeline.py --runs out/aws_gpu/replay/replay_aws_l4_reactive.json \
      out/aws_gpu/replay/replay_aws_l4_hybrid.json --out figures/replay_aws_l4
"""
import argparse
import json
import os
import sys

import numpy as np


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", nargs="+", default=["out/aws_gpu/replay/replay_aws_l4_reactive.json",
                                                  "out/aws_gpu/replay/replay_aws_l4_hybrid.json"])
    ap.add_argument("--out", default="figures/replay_aws_l4")
    a = ap.parse_args()

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "figures"))
    from final_figures import configure_style, COLORS
    configure_style()

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.0, 3.6), sharex=True, gridspec_kw={"height_ratios": [1.2, 1]})
    for k, f in enumerate(a.runs):
        d = json.load(open(f))
        s, m = d["summary"], d["minutes"]
        t = np.array([x["minute"] for x in m])
        cap = s["cap_tok_per_min"]
        if k == 0:
            ax1.plot(t, [x["issued_tok"] / 1e3 for x in m], color="#555555", lw=1.2, label="issued load")
        ax1.step(t, [x["ready"] * cap / 1e3 for x in m], where="post", color=COLORS[k], lw=3.0 if k == 0 else 1.4,
                 label=f"{s['policy']}: ready capacity")
        p95 = {}
        for r in d["requests"]:
            if r.get("ok"):
                p95.setdefault(r["minute"], []).append(r["ttft"])
        mm = sorted(p95)
        ax2.plot(mm, [np.percentile(p95[i], 95) for i in mm], color=COLORS[k], lw=1.2,
                 label=f"{s['policy']}: {s['slo_attainment_pct']:.2f}% of requests ≤ {s['slo_ttft_s']:g} s")
    ax2.axhline(2.0, color="#B00020", ls="--", lw=1)
    ax2.annotate("SLO", (59, 2.0), xytext=(0, 3), textcoords="offset points", fontsize=7, color="#B00020", ha="right")
    ax1.set_ylabel("k tokens/min")
    ax2.set_ylabel("p95 TTFT (s)")
    ax2.set_xlabel("Replay minute (real time)")
    for ax in (ax1, ax2):
        ax.grid(alpha=.3)
        ax.legend(fontsize=7, frameon=False, loc="upper left", ncol=3)
    ax1.set_ylim(0, None)
    ax2.set_ylim(0, None)
    fig.tight_layout()
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(f"{a.out}.{ext}", dpi=300, bbox_inches="tight")
    print(f"figure -> {a.out}.png/.pdf")


if __name__ == "__main__":
    main()
