"""Track-3 distributed-performance table for the EMR runs.

For each task and worker count p: elapsed time T_p, throughput N/T_p (records/s), speedup S_p = T_1/T_p,
efficiency E_p = S_p/p, estimated AWS cost of the run, and Spark UI / CloudWatch resource metrics
(executor CPU time, GC, shuffle, spill, peak executor heap, core-node CPU utilisation) when
out/emr/spark_metrics.csv (aws/collect_spark_metrics.py) has the run.

Cost = (p core + 1 primary) m5.xlarge x T_p x (EC2 on-demand + EMR fee), Seoul prices (AWS Price List API,
Dec 2026): 0.236 + 0.048 USD/h. Spot core workers cost ~0.04-0.06 USD/h in Dec 2026, so spot runs were cheaper;
the on-demand figure keeps cluster sizes comparable.

Repeated per-minute runs (out/emr/w{1,2,4}/report_w*_r{1,2,3}) are reported as mean and std. For the scale-out
tasks T_s, speedup and the resource metrics are from the first run; repeats (out/emr/final/{task}_w<p>_r<k>)
add T_mean_s and T_std_s.
Writes out/emr/perf_table.csv and out/emr/perf_table.md.
"""
import csv
import glob
import json
import os
import statistics as st

EC2, EMR = 0.236, 0.048
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def report(path):
    return json.load(open(glob.glob(os.path.join(path, "part-00000"))[0]))


def spark_metrics():
    f = os.path.join(ROOT, "out/emr/spark_metrics.csv")
    if not os.path.exists(f):
        return {}
    rows = list(csv.DictReader(open(f)))
    # app name is InferFlow-<tag>; keep the last completed app per tag
    return {r["app_name"].replace("InferFlow-", ""): r for r in rows}


def main():
    sm = spark_metrics()
    rows = []
    # scale-out tasks over all 54.7M requests
    for task in ("req", "sec"):
        reps, allT = {}, {}
        # first run per worker count in out/emr/final/{task}_w<p>/, repeats in {task}_w<p>_r<k>/
        for d in sorted(glob.glob(os.path.join(ROOT, f"out/emr/final/{task}_w*/report_*"))):
            r = report(d)
            allT.setdefault(r["workers"], []).append(r["timings"]["total_s"])
            if "_r" not in os.path.basename(os.path.dirname(d)):
                reps[r["workers"]] = (r, os.path.basename(d).split("_")[1:4])
        t1 = reps[1][0]["timings"]["total_s"]
        for p in sorted(reps):
            r, _ = reps[p]
            T = r["timings"]["total_s"]
            Ts = allT[p]
            n = r["raw_rows_total"]
            tag = r["tag"]
            m = sm.get(tag, {})
            run = float(m["executor_run_s"]) if m.get("executor_run_s") else None
            row = {"task": {"req": "per-request", "sec": "per-second"}[task], "workers": p, "repeats": len(Ts),
                   "T_s": round(T, 1), "T_mean_s": round(st.mean(Ts), 1),
                   "T_std_s": round(st.stdev(Ts), 1) if len(Ts) > 1 else "", "throughput_rows_per_s": round(n / T),
                   "etl_rows_per_s": round(r["timings"]["etl_rows_per_s"]),
                   "speedup": round(t1 / T, 2), "efficiency": round(t1 / T / p, 2),
                   "cost_usd": round((p + 1) * T / 3600 * (EC2 + EMR), 3)}
            for k in ("executor_cpu_s", "jvm_gc_s", "shuffle_write_gb", "spill_disk_gb", "spill_memory_gb",
                      "peak_executor_heap_gb", "core_cpu_util_avg_pct", "core_cpu_util_max_pct", "cpu_efficiency",
                      "tasks", "core_market"):
                row[k] = m.get(k, "")
            row["executor_work_ks"] = round(run / 1000, 1) if run else ""
            row["gc_pct"] = round(100 * float(m["jvm_gc_s"]) / run, 1) if run else ""
            rows.append(row)
    # repeated per-minute benchmark (1/2/4 workers x 3)
    base = None
    for p in (1, 2, 4):
        rs = [report(d) for d in sorted(glob.glob(os.path.join(ROOT, f"out/emr/w{p}/report_w{p}_r*")))]
        if not rs:
            continue
        # same definition as the paper (make_figures.emr_reports): ETL + aggregate + features + summed training
        Ts = [r["timings"]["etl_read_count_s"] + r["timings"]["aggregate_s"] + r["timings"]["featurize_s"]
              + sum(x.get("train_s", 0) for x in r["results"]) for r in rs]
        T = st.mean(Ts)
        base = base or T
        n = rs[0].get("raw_rows_total") or sum(rs[0].get("raw_rows", {}).values())
        ms = [sm.get(r["tag"], {}) for r in rs]
        shw = [float(x["shuffle_write_gb"]) for x in ms if x.get("shuffle_write_gb")]
        rows.append({"task": "per-minute (49.4M)", "workers": p, "repeats": len(rs), "T_s": round(T, 1),
                     "shuffle_write_gb": round(st.mean(shw), 3) if shw else "",
                     "spill_disk_gb": max((float(x["spill_disk_gb"]) for x in ms if x.get("spill_disk_gb")), default=""),
                     "T_std_s": round(st.stdev(Ts), 1) if len(Ts) > 1 else "",
                     "throughput_rows_per_s": round(n / T) if n else "",
                     "etl_rows_per_s": round(st.mean(r["timings"].get("etl_rows_per_s", 0) for r in rs)),
                     "speedup": round(base / T, 2), "efficiency": round(base / T / p, 2),
                     "cost_usd": round((p + 1) * T / 3600 * (EC2 + EMR), 3)})
    keys = list(dict.fromkeys(k for r in rows for k in r))
    out = os.path.join(ROOT, "out/emr/perf_table.csv")
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    cols = ["task", "workers", "repeats", "T_s", "T_mean_s", "T_std_s", "throughput_rows_per_s", "speedup", "efficiency",
            "cost_usd", "executor_work_ks", "gc_pct", "shuffle_write_gb", "spill_disk_gb", "peak_executor_heap_gb",
            "core_cpu_util_avg_pct"]
    md = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    md += ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows]
    open(os.path.join(ROOT, "out/emr/perf_table.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
