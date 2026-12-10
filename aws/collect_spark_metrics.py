"""Collect Spark UI evidence for finished EMR runs from EMR's off-cluster (persistent) Spark History Server.

For every project cluster (or --clusters), this:
  1. attaches a persistent app UI and opens its Spark History Server REST API (/shs/api/v1),
  2. saves the raw JSON of each application (applications, jobs, stages, allexecutors, environment),
  3. aggregates per application: executor run / CPU / GC time, input bytes, shuffle read/write bytes,
     memory and disk spill, peak executor JVM heap, task count,
  4. adds per-instance EC2 CPUUtilization from CloudWatch and the cluster's normalized instance-hours.

Output: out/emr/sparkui/<cluster>/<app>/*.json and out/emr/spark_metrics.csv (one row per application).
Usage:  AWS_PROFILE=... python aws/collect_spark_metrics.py [--region ap-northeast-2] [--clusters j-..,j-..]
Persistent UIs exist for 30 days after a cluster terminates.
"""
import argparse
import csv
import datetime as dt
import json
import os
import subprocess
import time
import urllib.request
from http.cookiejar import CookieJar


def aws(*args, region):
    out = subprocess.run(["aws", *args, "--region", region, "--output", "json"], capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    return json.loads(out.stdout) if out.stdout.strip() else {}


def open_shs(cluster, region):
    arn = aws("emr", "describe-cluster", "--cluster-id", cluster, region=region)["Cluster"]["ClusterArn"]
    try:
        ui = aws("emr", "create-persistent-app-ui", "--target-resource-arn", arn, region=region)["PersistentAppUIId"]
    except RuntimeError as e:
        raise RuntimeError(f"{cluster}: {e}")
    for _ in range(60):
        st = aws("emr", "describe-persistent-app-ui", "--persistent-app-ui-id", ui, region=region)["PersistentAppUI"]
        if st["PersistentAppUIStatus"] == "ATTACHED":
            break
        time.sleep(5)
    url = aws("emr", "get-persistent-app-ui-presigned-url", "--persistent-app-ui-id", ui,
              "--persistent-app-ui-type", "SHS", region=region)["PresignedURL"]
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    opener.open(url, timeout=60).read()                     # sets the session cookie
    base = url.split("/shs")[0] + "/shs/api/v1"

    def get(path):
        for attempt in range(3):
            try:
                return json.loads(opener.open(base + path, timeout=120).read())
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(3)
    return get


def cpu_util(cluster, region, start, end):
    """mean / max CPUUtilization (%) over the core instances of a cluster during [start, end]."""
    inst = aws("emr", "list-instances", "--cluster-id", cluster, "--instance-group-types", "CORE", region=region)
    vals = []
    for i in inst.get("Instances", []):
        r = aws("cloudwatch", "get-metric-statistics", "--namespace", "AWS/EC2", "--metric-name", "CPUUtilization",
                "--dimensions", f"Name=InstanceId,Value={i['Ec2InstanceId']}",
                "--start-time", start, "--end-time", end, "--period", "300",
                "--statistics", "Average", "Maximum", region=region)
        vals += r.get("Datapoints", [])
    if not vals:
        return None, None
    return (round(sum(v["Average"] for v in vals) / len(vals), 1), round(max(v["Maximum"] for v in vals), 1))


def summarize(get, app):
    aid = app["id"]
    stages = get(f"/applications/{aid}/stages")
    execs = get(f"/applications/{aid}/allexecutors")
    jobs = get(f"/applications/{aid}/jobs")
    env = get(f"/applications/{aid}/environment")
    s = lambda k: sum(st.get(k, 0) or 0 for st in stages)
    workers = [e for e in execs if e["id"] != "driver"]
    peak = [(e.get("peakMemoryMetrics") or {}).get("JVMHeapMemory", 0) for e in workers]
    att = app["attempts"][-1]
    row = {
        "app_id": aid, "app_name": app["name"],
        "duration_s": round(att["duration"] / 1000, 1),
        "start": att["startTime"], "end": att["endTime"],
        "jobs": len(jobs), "stages": len(stages), "tasks": s("numCompleteTasks"),
        "executors": len(workers),
        "executor_cores": sum(e.get("totalCores", 0) for e in workers),
        "executor_run_s": round(s("executorRunTime") / 1000, 1),
        "executor_cpu_s": round(s("executorCpuTime") / 1e9, 1),
        "jvm_gc_s": round(s("jvmGcTime") / 1000, 1) if stages and "jvmGcTime" in stages[0] else
                    round(sum(e.get("totalGCTime", 0) for e in workers) / 1000, 1),
        "input_gb": round(s("inputBytes") / 1e9, 3),
        "shuffle_read_gb": round(s("shuffleReadBytes") / 1e9, 3),
        "shuffle_write_gb": round(s("shuffleWriteBytes") / 1e9, 3),
        "spill_memory_gb": round(s("memoryBytesSpilled") / 1e9, 3),
        "spill_disk_gb": round(s("diskBytesSpilled") / 1e9, 3),
        "peak_executor_heap_gb": round(max(peak) / 1e9, 2) if peak else None,
        "executor_max_memory_gb": round(max((e.get("maxMemory", 0) for e in workers), default=0) / 1e9, 2),
    }
    row["cpu_efficiency"] = round(row["executor_cpu_s"] / row["executor_run_s"], 3) if row["executor_run_s"] else None
    return row, {"stages": stages, "allexecutors": execs, "jobs": jobs, "environment": env}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--region", default="ap-northeast-2")
    p.add_argument("--clusters", default="")
    p.add_argument("--name-prefix", default="inferflow")
    p.add_argument("--out", default="out/emr")
    a = p.parse_args()
    if a.clusters:
        clusters = [{"Id": c} for c in a.clusters.split(",")]
    else:
        after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        clusters = [c for c in aws("emr", "list-clusters", "--created-after", after, region=a.region)["Clusters"]
                    if c["Name"].startswith(a.name_prefix)]
    rows = []
    for c in clusters:
        cid = c["Id"]
        d = aws("emr", "describe-cluster", "--cluster-id", cid, region=a.region)["Cluster"]
        core = aws("emr", "list-instances", "--cluster-id", cid, "--instance-group-types", "CORE",
                   region=a.region).get("Instances", [])
        try:
            get = open_shs(cid, a.region)
            # the history server loads event logs lazily after attaching: poll until the list is stable
            apps, n_prev = get("/applications"), -1
            for _ in range(12):
                if len(apps) == n_prev:
                    break
                n_prev = len(apps)
                time.sleep(20)
                apps = get("/applications")
        except Exception as e:
            print(f"{cid}: no Spark history ({e})")
            continue
        for app in apps:
            if not app["attempts"][-1].get("completed"):
                continue
            try:
                row, raw = summarize(get, app)
            except Exception as e:
                print(f"{cid} {app['id']}: {e}")
                continue
            folder = os.path.join(a.out, "sparkui", cid, app["id"])
            os.makedirs(folder, exist_ok=True)
            for k, v in {"application": app, **raw}.items():
                with open(os.path.join(folder, f"{k}.json"), "w") as fh:
                    json.dump(v, fh)
            s0 = dt.datetime.strptime(row["start"][:19], "%Y-%m-%dT%H:%M:%S")
            s1 = dt.datetime.strptime(row["end"][:19], "%Y-%m-%dT%H:%M:%S")
            cpu_avg, cpu_max = cpu_util(cid, a.region, (s0 - dt.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                        (s1 + dt.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"))
            row.update({"cluster": cid, "cluster_name": d["Name"],
                        "core_workers": len({i["Ec2InstanceId"] for i in core}),
                        "core_market": ",".join(sorted({i.get("Market", "") for i in core})),
                        "instance_type": core[0].get("InstanceType", "") if core else "",
                        "cluster_normalized_instance_hours": d.get("NormalizedInstanceHours"),
                        "core_cpu_util_avg_pct": cpu_avg, "core_cpu_util_max_pct": cpu_max})
            rows.append(row)
            print(f"{cid} {row['app_name']}: {row['duration_s']} s, shuffle w {row['shuffle_write_gb']} GB, "
                  f"spill disk {row['spill_disk_gb']} GB, CPU {cpu_avg}%", flush=True)
    csv_path = os.path.join(a.out, "spark_metrics.csv")
    if os.path.exists(csv_path):                       # merge with earlier runs; newest row per app wins
        new = {r["app_id"] for r in rows}
        rows += [r for r in csv.DictReader(open(csv_path)) if r["app_id"] not in new]
    if rows:
        keys = list(dict.fromkeys(k for r in rows for k in r))
        with open(os.path.join(a.out, "spark_metrics.csv"), "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=keys)
            w.writeheader()
            w.writerows(sorted(rows, key=lambda r: str(r["start"])))
        print(f"wrote {len(rows)} rows to {a.out}/spark_metrics.csv")


if __name__ == "__main__":
    main()
