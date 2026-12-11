"""Final IEEE figures; run with ``python src/figures/final_figures.py``.

Only numpy, pandas and matplotlib are required beyond the standard library.
The input root defaults to the original checkout (which holds ignored results),
while the output defaults to figures/ relative to the current working directory.
Report-directory timestamps select the newest EMR run for each worker count;
filesystem modification time is the fallback for names without a timestamp.
"""

from __future__ import annotations

import argparse
import json
import re
import warnings
from pathlib import Path
from textwrap import fill

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import LogLocator, MaxNLocator, NullFormatter, ScalarFormatter
import numpy as np
import pandas as pd


DEFAULT_ROOT = Path(
    "C:/Users/USER/Documents/GitHub/Advanced-Big-Data-Tools-Final-Assignment"
)
SINGLE, DOUBLE, DPI = 3.5, 7.16, 300
# Reuse make_figures.py's DejaVu Sans, ink, muted axes, light grid and open
# spines. White paper and Okabe-Ito series colours replace the slide backdrop.
INK, MUTED, GRID = "#13005D", "#6E6491", "#E6D9EE"
BLUE, ORANGE, GREEN = "#0072B2", "#D55E00", "#009E73"
COLORS = (BLUE, ORANGE, GREEN, "#CC79A7", "#000000", "#56B4E9", "#E69F00")
MARKERS = ("o", "s", "^", "D", "v", "P", "X")
POLICY_LABELS = {
    "reactive": "Reactive", "mean": "Predictive\n(mean)",
    "q90": "Predictive\n(q90)", "hybrid": "Hybrid", "oracle": "Oracle",
}


def configure_style():
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 8.5,
        "axes.labelsize": 8.5, "xtick.labelsize": 8, "ytick.labelsize": 8,
        "legend.fontsize": 8, "axes.titlesize": 8.5,
        "axes.edgecolor": MUTED, "axes.labelcolor": INK,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK,
        "axes.facecolor": "white", "figure.facecolor": "white",
        "savefig.facecolor": "white", "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
        "grid.color": GRID, "grid.linewidth": 0.6,
        "lines.linewidth": 1.2, "lines.markersize": 4,
        "figure.dpi": DPI, "savefig.dpi": DPI,
        "pdf.fonttype": 42, "ps.fonttype": 42,
        "savefig.bbox": None,  # Preserve exact IEEE column widths.
    })


def read_json(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def require_files(paths):
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise FileNotFoundError("missing input(s): " + ", ".join(missing))


def numeric(frame, columns, positive=()):
    """Reject invalid measurements instead of silently dropping plot points."""
    frame = frame.copy()
    for column in columns:
        frame[column] = pd.to_numeric(frame[column], errors="raise")
        if not np.isfinite(frame[column].to_numpy(dtype=float)).all():
            raise ValueError(f"non-finite values in {column}")
    for column in positive:
        if (frame[column] <= 0).any():
            raise ValueError(f"{column} must be positive")
    return frame


def policy_key(name):
    name = name.lower().strip()
    if name.startswith("hybrid"):
        return "hybrid"
    if name.startswith("predictive"):
        if "q90" in name:
            return "q90"
        if "mean" in name:
            return "mean"
    return name


def read_policies(path):
    require_files([path])
    data = read_json(path)
    frame = numeric(pd.DataFrame(data["policies"]), ["slo_met_pct", "cost_usd"])
    if frame.empty or not frame.slo_met_pct.between(0, 100).all():
        raise ValueError(f"invalid SLO attainment in {path}")
    frame["key"] = frame.policy.map(policy_key)
    if frame.key.duplicated().any():
        raise ValueError(f"ambiguous policy names in {path}")
    return frame.set_index("key"), data


def newest_report(path):
    stamp = re.search(r"_(\d{9,})$", path.parent.name)
    return (int(stamp.group(1)) if stamp else path.stat().st_mtime, str(path))


def fig_emr_scaling(root):
    series, inputs = [], []
    for kind, label in (("req", "per-request (38M rows)"),
                        ("sec", "per-second (21M rows)")):
        selected = {}
        for path in (root / "out/emr/final").glob(f"{kind}_w*/report_*/part-00000"):
            match = re.fullmatch(rf"{kind}_w(\d+)", path.parents[1].name)
            if match:
                workers = int(match.group(1))
                if workers not in selected or newest_report(path) > newest_report(selected[workers]):
                    selected[workers] = path
        if not selected or 1 not in selected:
            raise FileNotFoundError(f"{kind}: need reports including a 1-worker baseline")
        rows = []
        for workers, path in sorted(selected.items()):
            report = read_json(path)
            if report["workers"] != workers:
                raise ValueError(f"worker count disagrees with directory: {path}")
            timing = report["timings"]
            rows.append((workers, timing["total_s"], timing["etl_rows_per_s"]))
            inputs.append(path)
        frame = numeric(pd.DataFrame(rows, columns=["workers", "runtime", "throughput"]),
                        ["workers", "runtime", "throughput"],
                        positive=["workers", "runtime", "throughput"])
        series.append((label, frame))

    fig, axes = plt.subplots(1, 3, figsize=(DOUBLE, 2.65))
    fig.subplots_adjust(left=.075, right=.985, bottom=.25, top=.82, wspace=.48)
    for (label, frame), color, marker in zip(series, COLORS, MARKERS):
        workers = frame.workers.to_numpy()
        speedup = frame.runtime.iloc[0] / frame.runtime
        for ax, values in zip(axes, [frame.runtime / 60, speedup, frame.throughput / 1e6]):
            ax.plot(workers, values, color=color, marker=marker, label=label)
    workers = sorted(set().union(*(set(frame.workers) for _, frame in series)))
    axes[0].set_yscale("log")
    # Plain-number ticks avoid superscripts smaller than the 8 pt minimum.
    axes[0].yaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5)))
    runtime_formatter = ScalarFormatter()
    runtime_formatter.set_scientific(False)
    axes[0].yaxis.set_major_formatter(runtime_formatter)
    axes[0].yaxis.set_minor_formatter(NullFormatter())
    axes[1].plot(workers, workers, "--", color=MUTED, linewidth=1, label="ideal")
    for ax, ylabel, panel in zip(axes,
            ["Runtime (min)", "Speedup vs. 1 worker", "ETL (million rows/s)"], "abc"):
        ax.set_xticks(workers)
        ax.set_xlabel(f"Workers\n({panel})")
        ax.set_ylabel(ylabel)
        ax.grid(axis="x", visible=False)
    handles, labels = axes[1].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False,
               bbox_to_anchor=(.53, .99), columnspacing=1.3)
    return fig, inputs


def fig_policies(root):
    datasets = ("azure_code", "azure_conv", "burstgpt")
    paths = [root / f"out/local/policies_{ds}_h3.json" for ds in datasets]
    frames = [read_policies(path)[0] for path in paths]
    # Offsets keep nearby mean/q90/hybrid points readable at column scale.
    offsets = [
        {"reactive": (-5, -7), "mean": (5, -2), "q90": (-5, -7),
         "hybrid": (-5, 7), "oracle": (5, 5)},
        {"reactive": (5, -8), "mean": (-5, 9), "q90": (-5, -8),
         "hybrid": (-8, 0), "oracle": (5, 5)},
        {"reactive": (-5, -8), "mean": (5, 6), "q90": (-5, 7),
         "hybrid": (5, 7), "oracle": (5, 5)},
    ]
    fig, axes = plt.subplots(1, 3, figsize=(DOUBLE, 2.9), sharey=True)
    fig.subplots_adjust(left=.085, right=.985, bottom=.25, top=.97, wspace=.18)
    for ax, frame, ds, panel, positions in zip(axes, frames, datasets, "abc", offsets):
        base = frame.loc["reactive", "cost_usd"]
        if base <= 0:
            raise ValueError("reactive cost must be positive")
        relative = frame.cost_usd / base
        span = max(float(relative.max() - relative.min()), .1)
        ax.set_xlim(relative.min() - .35 * span, relative.max() + .5 * span)
        ax.set_ylim(min(float(f.slo_met_pct.min()) for f in frames) - .9, 101.5)
        ax.axvline(1, color=MUTED, linestyle=":", linewidth=.8)
        for index, (key, row) in enumerate(frame.iterrows()):
            hybrid = key == "hybrid"
            dx, dy = positions.get(key, (5, 5))
            ax.scatter(row.cost_usd / base, row.slo_met_pct,
                       color=ORANGE if hybrid else BLUE,
                       marker="*" if hybrid else MARKERS[index % len(MARKERS)],
                       s=95 if hybrid else 25, edgecolors=INK, linewidths=.5, zorder=3)
            ax.annotate(POLICY_LABELS.get(key, row.policy),
                        (row.cost_usd / base, row.slo_met_pct), xytext=(dx, dy),
                        textcoords="offset points", fontsize=8,
                        fontweight="bold" if hybrid else "normal",
                        ha="left" if dx > 0 else "right",
                        va="bottom" if dy > 0 else "top", linespacing=1.05,
                        arrowprops={"arrowstyle": "-", "color": MUTED,
                                    "linewidth": .5, "shrinkA": 1, "shrinkB": 5})
        trace = {"azure_code": "Azure code", "azure_conv": "Azure conv.", "burstgpt": "BurstGPT"}[ds]
        ax.set_xlabel(f"Cost / reactive cost\n({panel}) {trace}")
        ax.xaxis.set_major_locator(MaxNLocator(4))
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("SLO attainment (%)")
    return fig, paths


def fig_forecast_q90(root):
    paths = [root / f"out/local/preds_azure_code_lstm{suffix}.csv" for suffix in ("", "_q90")]
    require_files(paths)
    frames = [numeric(pd.read_csv(path), ["b", "tok", "label", "prediction"])
              .sort_values("b").set_index("b") for path in paths]
    mean, q90 = frames
    if not mean.index.is_unique or not q90.index.is_unique:
        raise ValueError("duplicate forecast minute indices")
    if mean.empty or not mean.index.equals(q90.index):
        raise ValueError("mean and q90 test-window minute indices do not match")
    if not np.allclose(mean[["tok", "label"]], q90[["tok", "label"]]):
        raise ValueError("mean and q90 inputs disagree on actual observations")
    start = mean.index.min()
    hours = (mean.index.to_numpy() - start) / 60
    fig, ax = plt.subplots(figsize=(DOUBLE, 2.7))
    fig.subplots_adjust(left=.085, right=.985, bottom=.21, top=.84)
    for values, label, color, style, width in [
        (mean.label, "Actual", MUTED, "-", .85),
        (mean.prediction, "LSTM mean", BLUE, "-", 1.0),
        (q90.prediction, "LSTM q90", ORANGE, "--", 1.0),
    ]:
        ax.plot(hours, values / 1e6, label=label, color=color, linestyle=style, linewidth=width)
    ax.axvspan((28597646 - start) / 60, (28597706 - start) / 60,
               facecolor=GREEN, alpha=.16, linewidth=0, label="replay window")
    ax.set_xlim(hours.min(), hours.max())
    ax.set_ylim(bottom=0)
    ax.set_xlabel("Hours since start of test window")
    ax.set_ylabel("Tokens/min (millions)")
    ax.grid(axis="x", visible=False)
    fig.legend(*ax.get_legend_handles_labels(), loc="upper center", frameon=False,
               ncol=4, bbox_to_anchor=(.53, .99))
    return fig, paths


def fig_horizon(root):
    paths = [root / f"out/local/policies_azure_code_h{h}.json" for h in (3, 6)]
    frames = [read_policies(path)[0] for path in paths]
    keys = ["reactive", "mean", "hybrid"]
    fig, ax = plt.subplots(figsize=(SINGLE, 2.65))
    fig.subplots_adjust(left=.18, right=.97, bottom=.23, top=.82)
    x = np.arange(3)
    for frame, shift, color, hatch, horizon in zip(frames, [-.18, .18], COLORS, ["", "///"], [3, 6]):
        values = frame.loc[keys, "slo_met_pct"].to_numpy()
        bars = ax.bar(x + shift, values, width=.34, color=color, edgecolor="white",
                      linewidth=.6, hatch=hatch, label=f"{horizon} min")
        ax.bar_label(bars, labels=[f"{v:.1f}" for v in values], padding=3, fontsize=8)
    ax.set_xticks(x, ["Reactive", "Predictive\n(LSTM mean)", "Hybrid"])
    ax.set_ylim(94, 101)
    ax.set_ylabel("SLO attainment (%)")
    ax.grid(axis="x", visible=False)
    fig.legend(*ax.get_legend_handles_labels(), loc="upper center", ncol=2,
               frameon=False, bbox_to_anchor=(.57, .99), title="Forecast horizon",
               title_fontsize=8)
    return fig, paths


def fig_ddp_scaling(root):
    path = root / "out/local/lstm_distributed_azure_code.json"
    require_files([path])
    frame = numeric(pd.DataFrame(read_json(path)["runs"]),
                    ["procs", "train_s", "mae", "speedup"],
                    positive=["procs", "train_s", "speedup"]).sort_values("procs")
    if frame.empty or frame.procs.duplicated().any():
        raise ValueError("DDP needs one run per process count")
    fig, ax = plt.subplots(figsize=(SINGLE, 2.65))
    fig.subplots_adjust(left=.17, right=.82, bottom=.20, top=.83)
    x = np.arange(len(frame))
    ax.bar(x, frame.train_s, width=.55, color=BLUE, label="Training time")
    for index, row in enumerate(frame.itertuples()):
        ax.text(index, row.train_s * .08, f"MAE\n{row.mae / 1000:.1f}k",
                ha="center", va="bottom", fontsize=8, color="white")
    ax.set_xticks(x, [f"{p:g}" for p in frame.procs])
    ax.set_xlabel("Processes")
    ax.set_ylabel("Training time (s)")
    ax.set_ylim(0, frame.train_s.max() * 1.13)
    ax.grid(axis="x", visible=False)
    twin = ax.twinx()
    twin.spines["right"].set_visible(True)
    twin.grid(False)
    twin.plot(x, frame.speedup, "o-", color=ORANGE, label="Speedup")
    twin.set_ylabel("Speedup vs. 1 process")
    twin.set_ylim(0, max(2, frame.speedup.max() * 1.15))
    twin.tick_params(axis="y", colors=ORANGE)
    twin.yaxis.label.set_color(ORANGE)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = twin.get_legend_handles_labels()
    fig.legend(h1 + h2, l1 + l2, loc="upper center", ncol=2,
               frameon=False, bbox_to_anchor=(.5, .99))
    return fig, [path]


def fig_serving_hw(root):
    paths = sorted((root / "out/serving").glob("profile_*.json"))
    if not paths:
        raise FileNotFoundError("no out/serving/profile_*.json inputs")
    profiles = []
    for path in paths:
        data = read_json(path)
        frame = numeric(pd.DataFrame(data["levels"]),
                        ["concurrency", "out_tok_per_s", "ttft_p95"],
                        positive=["concurrency", "out_tok_per_s"]).sort_values("concurrency")
        if frame.empty:
            raise ValueError(f"empty serving levels: {path}")
        nice = {"laptop-cpu-llamacpp-q4km": "Laptop CPU, llama.cpp Q4", "laptop-igpu-vulkan-q4km": "Laptop iGPU, llama.cpp Q4",
                "r9700-llamacpp-q4km": "R9700, llama.cpp Q4", "r9700-vllm-bf16": "R9700, vLLM BF16", "g6.2xlarge-L4-vllm-fp8": "AWS L4 (g6.2xlarge), vLLM FP8"}
        profiles.append((nice.get(data["label"], data["label"]), frame))
    # Reserve space for all profiles, including files added after this script.
    legend_height = .19 * sum(max(1, len(fill(label, 34).splitlines())) for label, _ in profiles) + .15
    height = max(2.65, 2.1 + legend_height)
    fig, ax = plt.subplots(figsize=(SINGLE, height))
    fig.subplots_adjust(left=.19, right=.97, bottom=.5 / height,
                        top=1 - legend_height / height)
    for index, (label, frame) in enumerate(profiles):
        ax.plot(frame.concurrency, frame.out_tok_per_s,
                color=COLORS[index % len(COLORS)], marker=MARKERS[index % len(MARKERS)],
                linestyle=["-", "--", "-.", ":"][(index // len(COLORS)) % 4],
                label=fill(label, 34))
    ax.set_yscale("log")
    # Scalar labels are easier to read over the current narrow log range.
    if max(f.out_tok_per_s.max() for _, f in profiles) / min(f.out_tok_per_s.min() for _, f in profiles) < 10:
        ax.yaxis.set_major_formatter(ScalarFormatter())
        ax.yaxis.set_minor_formatter(ScalarFormatter())
    ax.set_xscale("log", base=2)
    ticks = sorted(set().union(*(set(frame.concurrency) for _, frame in profiles)))
    ax.set_xticks(ticks)
    ax.set_xticklabels([str(int(t)) for t in ticks])
    ax.xaxis.set_minor_locator(plt.NullLocator())
    ax.set_xlabel("Concurrency")
    ax.set_ylabel("Output tokens/s (log scale)")
    ax.margins(y=.2)
    ax.grid(axis="x", visible=False)
    fig.legend(*ax.get_legend_handles_labels(), loc="upper center", frameon=False,
               bbox_to_anchor=(.56, .99))
    return fig, paths


def fig_emr_resources(root):
    """Per-request task: total executor time split into CPU, JVM GC and other (I/O, spill, waiting), plus disk spill."""
    path = root / "out/emr/spark_metrics.csv"
    require_files([path])
    m = pd.read_csv(path)
    m = m[m.app_name.str.contains(r"InferFlow-req_w\d_r1", regex=True)].copy()
    m["p"] = m.app_name.str.extract(r"req_w(\d)").astype(int)
    m = m.sort_values("p").drop_duplicates("p", keep="last")
    cpu, gc = m.executor_cpu_s / 1000, m.jvm_gc_s / 1000
    other = (m.executor_run_s / 1000 - cpu - gc).clip(lower=0)
    fig, ax = plt.subplots(figsize=(SINGLE, 2.65))
    fig.subplots_adjust(left=.17, right=.83, bottom=.2, top=.8)
    x = np.arange(len(m))
    ax.bar(x, cpu, .6, color=BLUE, label="CPU")
    ax.bar(x, gc, .6, bottom=cpu, color=ORANGE, label="JVM GC")
    ax.bar(x, other, .6, bottom=cpu + gc, color="#BBBBBB", label="other (I/O, spill, wait)")
    ax.set_xticks(x, [str(p) for p in m.p])
    ax.set_xlabel("Workers")
    ax.set_ylabel("Total executor time (ks)")
    ax.grid(axis="x", visible=False)
    twin = ax.twinx()
    twin.spines["right"].set_visible(True)
    twin.grid(False)
    twin.plot(x, m.spill_disk_gb, "D-", color=GREEN, label="disk spill (GB)")
    twin.set_ylabel("Disk spill (GB)")
    twin.set_ylim(0, max(3, m.spill_disk_gb.max() * 1.2))
    twin.tick_params(axis="y", colors=GREEN)
    twin.yaxis.label.set_color(GREEN)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = twin.get_legend_handles_labels()
    fig.legend(h1 + h2, l1 + l2, loc="upper center", ncol=2, frameon=False, bbox_to_anchor=(.5, .99), fontsize=7)
    return fig, [path]


FIGURES = {
    "emr_scaling": fig_emr_scaling, "policies": fig_policies,
    "forecast_q90": fig_forecast_q90, "horizon": fig_horizon,
    "ddp_scaling": fig_ddp_scaling, "serving_hw": fig_serving_hw, "emr_resources": fig_emr_resources,
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT,
                        help="Input checkout containing out/ (default: %(default)s)")
    parser.add_argument("--out", type=Path, default=Path("figures"),
                        help="Output directory (default: figures/ in current directory)")
    args = parser.parse_args(argv)
    root, out = args.root.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    configure_style()
    manifest = {}
    for name, build in FIGURES.items():
        try:
            fig, inputs = build(root)
        except (OSError, ValueError, KeyError, TypeError) as error:
            warnings.warn(f"Skipping {name}: {error}", stacklevel=1)
            plt.close("all")
            continue
        try:
            for extension in ("png", "pdf"):
                fig.savefig(out / f"{name}.{extension}", dpi=DPI)
        finally:
            plt.close(fig)
        manifest[name] = [str(path.resolve()) for path in inputs]
        print(f"Rendered {name}.png + {name}.pdf ({len(inputs)} input files)")
    (out / "final_figures_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Rendered {len(manifest)}/{len(FIGURES)} figures in {out}")


if __name__ == "__main__":
    main()
