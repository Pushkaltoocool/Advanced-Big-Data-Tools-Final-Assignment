"""InferFlow: Spark pipeline for LLM workload forecasting.

One script, run identically on a laptop (local[*]) and on AWS EMR:
  1. ETL      raw BurstGPT + Azure LLM traces -> unified request table (verified counts)
  2. Aggregate per-dataset time buckets (default 60 s), zero-filled
  3. Features lags, rolling stats, time-of-day; target = total tokens at t+h
  4. Split    chronological 70/15/15 per dataset (no shuffling, no leakage)
  5. Models   persistence, seasonal-naive, MLlib LR / RF / GBT, request-only GBT ablation
  6. Report   MAE, RMSE, R2, spike MAE, spike under-prediction, train/inference time, throughput

Usage:
  spark-submit inferflow_spark.py --input data/raw --output out/local --horizon 3 --tag local8

Two scale-out tasks added for the final (both read all 54.8M requests with --with-bgp3):
  --task series --res 1 --horizon 180 --label-window 60
        per-second series: label = tokens in the 60 s ending 3 min ahead, refreshed every second
        (60x the rows of the per-minute table; windows computed in overlapping time chunks)
  --task requests
        one row per request: predict its output tokens at arrival (~38M training rows)
"""
import argparse
import json
import math
import os
import time

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F
from pyspark.ml import Pipeline
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.regression import LinearRegression, RandomForestRegressor, GBTRegressor

LAGS = [1, 2, 3, 4, 5, 10, 15, 30, 60]
ROLL = [5, 15, 60]
FINE_LAGS_S = [1, 2, 3, 5, 10, 30]              # per-second series: lags in seconds
FINE_WINS_S = [5, 15, 60, 300, 900, 3600]       # trailing window sums in seconds
FINE_SD_S = [60, 300, 900]                      # trailing window std in seconds


def parse():
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, help="dir holding BurstGPT_*.csv and AzureLLMInferenceTrace_*.csv")
    p.add_argument("--output", required=True)
    p.add_argument("--res", type=int, default=60, help="bucket size in seconds")
    p.add_argument("--horizon", type=int, default=3, help="forecast horizon in buckets")
    p.add_argument("--task", default="series", choices=["series", "requests"])
    p.add_argument("--models", default=None, help="default: all variants (series) or lr,lr_log,gbt_log (requests)")
    p.add_argument("--datasets", default=None, help="default: every dataset loaded")
    p.add_argument("--with-bgp3", action="store_true", help="also read BurstGPT_3.csv (days 225-335) as dataset burstgpt_late")
    p.add_argument("--label-window", type=int, default=1, help="label = token sum over this many buckets ending at t+h")
    p.add_argument("--chunk", type=int, default=21600, help="seconds per time chunk for fine-resolution windows")
    p.add_argument("--gbt-iter", type=int, default=60)
    p.add_argument("--tag", default="run")
    p.add_argument("--workers", type=int, default=0, help="core nodes, recorded only")
    p.add_argument("--save-preds", action="store_true")
    return p.parse_args()


def timed(fn):
    t0 = time.perf_counter()
    out = fn()
    return out, time.perf_counter() - t0


def load_raw(spark, src, with_bgp3=False):
    """Unify both trace families into (dataset, ts, in_tok, out_tok, model, log_type, session, failed)."""
    bg = (spark.read.option("header", True).option("inferSchema", False)
          .csv([f"{src}/BurstGPT_1.csv", f"{src}/BurstGPT_2.csv"]))
    bg = bg.select(
        F.lit("burstgpt").alias("dataset"),
        F.col("Timestamp").cast("double").alias("ts"),
        F.col("Request tokens").cast("long").alias("in_tok"),
        F.col("Response tokens").cast("long").alias("out_tok"),
        F.col("Model").alias("model"),
        F.col("Log Type").alias("log_type"),
        F.lit(None).cast("string").alias("session"),
    )
    if with_bgp3:
        # third BurstGPT release: days 225-335 of the same clock, with session ids (104-day gap -> own series)
        b3 = spark.read.option("header", True).csv(f"{src}/BurstGPT_3.csv").select(
            F.lit("burstgpt_late").alias("dataset"),
            F.col("Timestamp").cast("double").alias("ts"),
            F.col("Request tokens").cast("long").alias("in_tok"),
            F.col("Response tokens").cast("long").alias("out_tok"),
            F.col("Model").alias("model"),
            F.col("Log Type").alias("log_type"),
            F.col("Session ID").alias("session"),
        )
        bg = bg.unionByName(b3)
    az = (spark.read.option("header", True).csv(f"{src}/AzureLLMInferenceTrace_*_1week.csv")
          .withColumn("_f", F.input_file_name()))
    az = az.select(
        F.when(F.col("_f").contains("_code_"), "azure_code").otherwise("azure_conv").alias("dataset"),
        # timestamps carry microseconds and +00:00; keep seconds since epoch as double
        # some rows have no fractional seconds; a plain cast handles both forms and the offset
        (F.unix_micros(F.col("TIMESTAMP").cast("timestamp")) / 1e6).alias("ts"),
        F.col("ContextTokens").cast("long").alias("in_tok"),
        F.col("GeneratedTokens").cast("long").alias("out_tok"),
        F.lit("azure").alias("model"),
        F.lit("azure").alias("log_type"),
        F.lit(None).cast("string").alias("session"),
    )
    df = bg.unionByName(az).where(F.col("ts").isNotNull())
    # BurstGPT logs failed requests with 0 response tokens
    return df.withColumn("failed", (F.col("out_tok") == 0).cast("int"))


def aggregate(raw, res):
    agg = (raw.withColumn("b", F.floor(F.col("ts") / res).cast("long"))
           .groupBy("dataset", "b")
           .agg(F.count("*").alias("req"), F.sum("in_tok").alias("in_tok"),
                F.sum("out_tok").alias("out_tok"), F.sum("failed").alias("fails"),
                F.sum(F.when(F.col("model") == "GPT-4", 1).otherwise(0)).alias("gpt4")))
    # zero-fill empty buckets so lags mean "k buckets ago", not "k rows ago"
    bounds = agg.groupBy("dataset").agg(F.min("b").alias("lo"), F.max("b").alias("hi"))
    grid = bounds.select("dataset", F.explode(F.sequence("lo", "hi")).alias("b"))
    full = (grid.join(agg, ["dataset", "b"], "left").na.fill(0)
            .withColumn("tok", F.col("in_tok") + F.col("out_tok")))
    return full


def featurize(df, res, h):
    w = Window.partitionBy("dataset").orderBy("b")
    out = df
    for k in LAGS:
        out = out.withColumn(f"tok_l{k}", F.lag("tok", k).over(w))
        out = out.withColumn(f"req_l{k}", F.lag("req", k).over(w))
    for r in ROLL:
        wr = w.rowsBetween(-(r - 1), 0)
        out = (out.withColumn(f"tok_m{r}", F.avg("tok").over(wr))
               .withColumn(f"tok_s{r}", F.stddev("tok").over(wr))
               .withColumn(f"tok_x{r}", F.max("tok").over(wr))
               .withColumn(f"req_m{r}", F.avg("req").over(wr)))
    per_day = 86400 // res
    sec_of_day = (F.col("b") * res) % 86400
    out = (out.withColumn("tod_sin", F.sin(2 * math.pi * sec_of_day / 86400))
           .withColumn("tod_cos", F.cos(2 * math.pi * sec_of_day / 86400))
           .withColumn("dow", F.floor(F.col("b") * res / 86400) % 7)
           .withColumn("tok_day", F.lag("tok", per_day - h).over(w))   # same slot yesterday as target
           .withColumn("out_share", F.col("out_tok") / F.greatest(F.col("tok"), F.lit(1)))
           .withColumn("label", F.lead("tok", h).over(w).cast("double")))
    return out.na.drop()


def featurize_fine(df, res, h, lw, chunk_s):
    """Features for fine buckets (e.g. 1 s) that scale out.

    A window partitioned only by dataset puts a whole trace in one task, which is fine for
    ~175k minutes but not for ~20M seconds. Instead the time axis is cut into chunks; each chunk
    also receives copies of the rows it needs from its neighbours (look-back halo for lags and
    trailing windows, look-ahead halo for the label), windows run per (dataset, chunk), and only
    each chunk's own rows are kept. Trailing sums come from a running sum, O(n) per chunk.
    """
    wins = {s: max(1, s // res) for s in FINE_WINS_S}
    lags = {s: max(1, s // res) for s in FINE_LAGS_S}
    hb = max(list(wins.values()) + list(lags.values()) + [lw]) + 1
    hf = h
    C = chunk_s // res
    assert C > hb + hf, "chunk too small for the halos"
    c = F.floor(F.col("b") / C)
    off = F.col("b") - c * C
    copies = F.array(F.struct(c.alias("chunk"), F.lit(1).alias("core")),
                     F.when(off >= C - hb, F.struct((c + 1).alias("chunk"), F.lit(0).alias("core"))),
                     F.when(off < hf, F.struct((c - 1).alias("chunk"), F.lit(0).alias("core"))))
    x = (df.withColumn("cp", F.explode(F.filter(copies, lambda e: e.isNotNull())))
         .withColumn("chunk", F.col("cp.chunk")).withColumn("core", F.col("cp.core")).drop("cp"))
    w = Window.partitionBy("dataset", "chunk").orderBy("b")
    run = w.rowsBetween(Window.unboundedPreceding, 0)
    x = (x.withColumn("cs_t", F.sum(F.col("tok").cast("double")).over(run))
         .withColumn("cs_r", F.sum(F.col("req").cast("double")).over(run))
         .withColumn("cs_t2", F.sum(F.col("tok").cast("double") ** 2).over(run)))
    for sec, k in lags.items():
        x = x.withColumn(f"tok_l{sec}", F.lag("tok", k).over(w))
    for sec, k in wins.items():
        x = (x.withColumn(f"tok_w{sec}", F.col("cs_t") - F.lag("cs_t", k).over(w))
             .withColumn(f"req_w{sec}", F.col("cs_r") - F.lag("cs_r", k).over(w)))
        if sec in FINE_SD_S:
            s2 = F.col("cs_t2") - F.lag("cs_t2", k).over(w)
            x = x.withColumn(f"tok_sd{sec}", F.sqrt(F.greatest(s2 / k - (F.col(f"tok_w{sec}") / k) ** 2, F.lit(0.0))))
    x = (x.withColumn("tok_x60", F.max("tok").over(w.rowsBetween(-(wins[60] - 1), 0)))
         .withColumn("tok_cur", (F.col("cs_t") - F.lag("cs_t", lw).over(w)) if lw > 1 else F.col("tok").cast("double"))
         .withColumn("label", F.lead("tok_cur", h).over(w).cast("double"))
         .where("core = 1").drop("cs_t", "cs_r", "cs_t2", "chunk", "core"))
    per_day = 86400 // res
    sec_of_day = (F.col("b") * res) % 86400
    x = (x.withColumn("tod_sin", F.sin(2 * math.pi * sec_of_day / 86400))
         .withColumn("tod_cos", F.cos(2 * math.pi * sec_of_day / 86400))
         .withColumn("dow", F.floor(F.col("b") * res / 86400) % 7)
         .withColumn("out_share", F.col("out_tok") / F.greatest(F.col("tok"), F.lit(1))))
    # seasonal naive: the label quantity one day before the target slot (a shuffle join, not a huge lag)
    day = x.select("dataset", (F.col("b") - h + per_day).alias("b"), F.col("tok_cur").alias("tok_day"))
    return x.join(day, ["dataset", "b"], "left").na.drop()


def split(df):
    # bounds via a small aggregate + broadcast join: a dataset-wide window would put a trace in one task
    bounds = df.groupBy("dataset").agg(F.min("b").alias("_lo"), F.max("b").alias("_hi"))
    df = (df.join(F.broadcast(bounds), "dataset")
          .withColumn("pos", (F.col("b") - F.col("_lo")) / (F.col("_hi") - F.col("_lo"))).drop("_lo", "_hi"))
    return (df.where("pos < 0.70"), df.where("pos >= 0.70 AND pos < 0.85"), df.where("pos >= 0.85"))


def metrics(pdf_pred, spike_thr):
    """pdf_pred: Spark DF with label, prediction. Returns dict of error metrics."""
    e = pdf_pred.select(
        F.avg(F.abs(F.col("prediction") - F.col("label"))).alias("mae"),
        F.sqrt(F.avg((F.col("prediction") - F.col("label")) ** 2)).alias("rmse"),
        F.avg("label").alias("mean_y"),
        F.variance("label").alias("var_y"),
        F.avg(F.when(F.col("label") >= spike_thr, F.abs(F.col("prediction") - F.col("label")))).alias("spike_mae"),
        F.avg(F.when(F.col("label") >= spike_thr, (F.col("prediction") < F.col("label")).cast("double"))).alias("spike_under"),
        F.avg(F.when(F.col("label") >= spike_thr, F.col("prediction") / F.col("label"))).alias("spike_ratio"),
        F.sum(F.when(F.col("label") >= spike_thr, 1).otherwise(0)).alias("n_spike"),
        F.count("*").alias("n"),
    ).first().asDict()
    e["r2"] = 1 - (e["rmse"] ** 2) / e["var_y"] if e["var_y"] else None
    return e


def model_specs(gbt_iter):
    lab = dict(labelCol="label_log", predictionCol="pred_log")
    return {
        "lr": ("Linear Regression", "raw", lambda: LinearRegression(maxIter=50, regParam=0.01, elasticNetParam=0.0)),
        "rf": ("Random Forest", "raw", lambda: RandomForestRegressor(numTrees=60, maxDepth=10, subsamplingRate=0.8, seed=7)),
        "gbt": ("GBT", "raw", lambda: GBTRegressor(maxIter=gbt_iter, maxDepth=6, stepSize=0.1, seed=7)),
        "gbt_req": ("GBT", "req", lambda: GBTRegressor(maxIter=gbt_iter, maxDepth=6, stepSize=0.1, seed=7)),
        "lr_log": ("Linear Regression", "log", lambda: LinearRegression(maxIter=50, regParam=0.01, **lab)),
        "rf_log": ("Random Forest", "log", lambda: RandomForestRegressor(numTrees=60, maxDepth=10, subsamplingRate=0.8, seed=7, **lab)),
        "gbt_log": ("GBT", "log", lambda: GBTRegressor(maxIter=gbt_iter, maxDepth=6, stepSize=0.1, seed=7, **lab)),
    }


def fit_eval(key, label, cols, est, tr, te, n_tr, n_te, base, spike_thr, by_dataset=False):
    """Fit one MLlib pipeline, time it, score the test set. Returns (rows, fitted model, cached predictions)."""
    pipe = Pipeline(stages=[VectorAssembler(inputCols=cols, outputCol="features"), est])
    model, t_train = timed(lambda: pipe.fit(tr))
    pred = model.transform(te)
    if key.endswith("_log"):
        pred = pred.withColumn("prediction", F.greatest(F.expm1("pred_log"), F.lit(0.0)))
    pred = pred.cache()
    _, t_inf = timed(pred.count)              # forces inference over the whole test set
    feat = {"req": "request-only", "log": "token-aware, log target"}.get(key.split("_")[-1], "token-aware")
    common = {"model": label, "features": feat, "key": key, "train_s": t_train, "infer_s": t_inf,
              "infer_rows_per_s": n_te / t_inf, "train_rows_per_s": n_tr / t_train}
    rows = [{**base, **common, **metrics(pred, spike_thr)}]
    if by_dataset:
        for ds in base["datasets"]:
            rows.append({**base, **common, "dataset": ds, **metrics(pred.where(F.col("dataset") == ds), spike_thr)})
    imp = model.stages[-1].featureImportances if hasattr(model.stages[-1], "featureImportances") else None
    if imp is not None:
        rows[0]["top_features"] = sorted(zip(cols, imp.toArray().tolist()), key=lambda t: -t[1])[:8]
    print(json.dumps({k: rows[0][k] for k in ("dataset", "model", "features", "mae", "rmse", "r2", "train_s")}, default=str))
    return rows, model, pred


def run_series(spark, a, raw, report, T):
    sc = spark.sparkContext
    agg = aggregate(raw, a.res).cache()
    n_buckets, T["aggregate_s"] = timed(agg.count)
    report["buckets"] = n_buckets
    stats = (agg.groupBy("dataset").agg(F.count("*").alias("buckets"), F.avg("req").alias("req_mean"),
                                        F.max("req").alias("req_max"), F.avg("tok").alias("tok_mean"),
                                        F.max("tok").alias("tok_max"),
                                        F.avg((F.col("req") == 0).cast("double")).alias("empty_frac"),
                                        F.sum("fails").alias("fails"))
             .collect())
    report["series_stats"] = {r["dataset"]: r.asDict() for r in stats}
    agg.write.mode("overwrite").parquet(f"{a.output}/series_res{a.res}")
    raw.unpersist()

    # ---- 3. features + 4. split --------------------------------------------------------------
    if a.res >= 60:
        feats = featurize(agg, a.res, a.horizon)
    else:
        feats = featurize_fine(agg, a.res, a.horizon, a.label_window, a.chunk)
    feats = feats.repartition(max(8, sc.defaultParallelism), "dataset", "b").cache()
    n_feat, T["featurize_s"] = timed(feats.count)
    agg.unpersist()
    report["feature_rows"] = n_feat
    feats.write.mode("overwrite").parquet(f"{a.output}/features_res{a.res}_h{a.horizon}")

    pers = "tok_cur" if "tok_cur" in feats.columns else "tok"
    tok_cols = [c for c in feats.columns if c.startswith("tok_")] + ["out_share", "tod_sin", "tod_cos", "dow", "fails", "gpt4"]
    req_cols = [c for c in feats.columns if c.startswith("req_")] + ["req", "tod_sin", "tod_cos", "dow"]
    full_cols = sorted(set(tok_cols + req_cols + ["tok", "req", "in_tok", "out_tok"]))
    report["n_features"] = {"token_aware": len(full_cols), "request_only": len(req_cols)}
    keys = (a.models or "lr,rf,gbt,gbt_req,lr_log,rf_log,gbt_log").replace("+", ",").split(",")
    # log1p views of the count-valued features + label: load is heavy-tailed and shifts level
    lin = {"tod_sin", "tod_cos", "dow", "out_share"}
    log_cols = [c if c in lin else f"lg_{c}" for c in full_cols]
    keep = ["dataset", "b", "label", pers, "tok_day"] + full_cols
    if any(k.endswith("_log") for k in keys):
        for c in full_cols:
            if c not in lin:
                feats = feats.withColumn(f"lg_{c}", F.log1p(F.greatest(F.col(c).cast("double"), F.lit(0.0))))
        feats = feats.withColumn("label_log", F.log1p(F.col("label")))
        keep += [c for c in log_cols if c not in lin] + ["label_log"]
    feats = feats.select(*dict.fromkeys(keep))     # only what the models read: smaller cached train/test

    train_all, val_all, test_all = split(feats)
    nparts = 2 * sc.defaultParallelism       # 2 tasks per core: scales with the worker count
    report["train_partitions"] = nparts
    specs = model_specs(a.gbt_iter)
    results = []
    datasets = a.datasets.split(",") if a.datasets else sorted(report["raw_rows"])
    for ds in datasets:
        tr = train_all.where(F.col("dataset") == ds).repartition(nparts).cache()
        te = test_all.where(F.col("dataset") == ds).repartition(nparts).cache()
        n_tr, n_te = tr.count(), te.count()
        if n_tr == 0:
            continue
        spike_thr = tr.approxQuantile("label", [0.95], 0.001)[0]
        base = {"dataset": ds, "n_train": n_tr, "n_test": n_te, "spike_thr_p95": spike_thr}

        # baselines need no training
        for name, col in [("persistence", pers), ("seasonal_naive", "tok_day")]:
            pred = te.withColumn("prediction", F.col(col).cast("double"))
            results.append({**base, "model": name, "features": "-", "train_s": 0.0, **metrics(pred, spike_thr)})

        for key in keys:
            label, kind, mk = specs[key]
            cols = {"raw": full_cols, "req": req_cols, "log": log_cols}[kind]
            rows, _, pred = fit_eval(key, label, cols, mk(), tr, te, n_tr, n_te, base, spike_thr)
            results += rows
            if a.save_preds and ds == "burstgpt":
                (pred.select("b", F.col(pers).alias("tok"), "label", "prediction").coalesce(1)
                 .write.mode("overwrite").option("header", True).csv(f"{a.output}/preds_{ds}_{key}"))
            pred.unpersist()
        tr.unpersist(); te.unpersist()
    return results


def run_requests(spark, a, raw, report, T):
    """One row per request: predict its output tokens from what is known when it arrives."""
    sc = spark.sparkContext
    nparts = 2 * sc.defaultParallelism
    t0 = time.perf_counter()
    minute = F.floor(F.col("ts") / 60).cast("long")
    # load context from completed minutes: tiny tables (one row per minute), broadcast to every task
    ctx1 = (raw.groupBy("dataset", minute.alias("m"))
            .agg(F.count("*").alias("p1_req"), F.avg("in_tok").alias("p1_in"))
            .withColumn("m", F.col("m") + 1))                   # previous minute: arrivals are known
    ctx2 = (raw.where("out_tok > 0").groupBy("dataset", minute.alias("m"))
            .agg(F.avg(F.log1p("out_tok")).alias("p2_lout"), F.avg("out_tok").alias("p2_out"))
            .withColumn("m", F.col("m") + 2))                   # two minutes back: those responses are done
    r = (raw.where("out_tok > 0").withColumn("m", minute)
         .join(F.broadcast(ctx1), ["dataset", "m"], "left").join(F.broadcast(ctx2), ["dataset", "m"], "left"))
    # conversation history (BurstGPT_3 only has session ids); a null-key window would be one giant task
    ws = Window.partitionBy("session").orderBy("ts")
    hist = (r.where(F.col("session").isNotNull())
            .withColumn("s_prev_out", F.lag("out_tok").over(ws)).withColumn("s_prev_in", F.lag("in_tok").over(ws))
            .withColumn("s_idx", F.row_number().over(ws) - 1))
    r = hist.unionByName(r.where(F.col("session").isNull()).withColumn("s_prev_out", F.lit(None).cast("long"))
                         .withColumn("s_prev_in", F.lit(None).cast("long")).withColumn("s_idx", F.lit(0)))
    sec_of_day = F.col("ts") % 86400
    datasets = sorted(report["raw_rows"])
    r = r.select(
        "dataset", "ts", "model", "log_type", F.col("out_tok").cast("double").alias("label"),
        F.log1p(F.col("out_tok").cast("double")).alias("label_log"),
        F.log1p("in_tok").alias("lg_in"), F.col("in_tok").cast("double").alias("in_tok"),
        (F.col("model") == "GPT-4").cast("double").alias("is_gpt4"),
        (F.col("log_type") == "API log").cast("double").alias("is_api"),
        *[(F.col("dataset") == d).cast("double").alias(f"ds_{d}") for d in datasets],
        F.sin(2 * math.pi * sec_of_day / 86400).alias("tod_sin"), F.cos(2 * math.pi * sec_of_day / 86400).alias("tod_cos"),
        (F.floor(F.col("ts") / 86400) % 7).cast("double").alias("dow"),
        F.log1p(F.coalesce("p1_req", F.lit(0))).alias("lg_p1_req"), F.log1p(F.coalesce("p1_in", F.lit(0.0))).alias("lg_p1_in"),
        F.coalesce("p2_lout", F.lit(0.0)).alias("p2_lout"), F.coalesce("p2_out", F.lit(0.0)).alias("p2_out"),
        F.log1p(F.coalesce("p2_out", F.lit(0.0))).alias("lg_p2_out"),
        F.col("s_prev_out").isNotNull().cast("double").alias("s_has_prev"),
        F.log1p(F.coalesce("s_prev_out", F.lit(0))).alias("lg_s_prev_out"),
        F.log1p(F.coalesce("s_prev_in", F.lit(0))).alias("lg_s_prev_in"),
        F.log1p("s_idx").alias("lg_s_idx"))
    cols = [c for c in r.columns if c not in ("dataset", "ts", "model", "log_type", "label", "label_log", "p2_out")]
    report["n_features"] = {"request": len(cols)}
    # chronological split per dataset on request order (row quantiles of the timestamp)
    q = (r.groupBy("dataset").agg(F.percentile_approx("ts", [0.70, 0.85], 10000).alias("q"))
         .select("dataset", F.col("q")[0].alias("q70"), F.col("q")[1].alias("q85")))
    r = r.join(F.broadcast(q), "dataset")
    tr = r.where("ts < q70").drop("q70", "q85").repartition(nparts).cache()
    te = r.where("ts >= q85").drop("q70", "q85").repartition(nparts).cache()
    n_tr, n_te = tr.count(), te.count()
    T["req_features_s"] = time.perf_counter() - t0
    report["request_rows"] = {"train": n_tr, "test": n_te}
    spike_thr = tr.approxQuantile("label", [0.95], 0.001)[0]
    base = {"dataset": "all", "datasets": datasets, "n_train": n_tr, "n_test": n_te, "spike_thr_p95": spike_thr}
    results = []

    # baselines: median output of this (trace, model, log type) in training; last-minutes' mean output
    med = tr.groupBy("dataset", "model", "log_type").agg(F.percentile_approx("label", 0.5, 10000).alias("grp_med"))
    te_b = te.join(F.broadcast(med), ["dataset", "model", "log_type"], "left").cache()
    for name, col in [("group median", F.coalesce("grp_med", F.lit(0.0))),
                      ("recent mean", F.when(F.col("p2_out") > 0, F.col("p2_out")).otherwise(F.coalesce("grp_med", F.lit(0.0))))]:
        pred = te_b.withColumn("prediction", col.cast("double"))
        results.append({**base, "model": name, "features": "-", "train_s": 0.0, **metrics(pred, spike_thr)})
        for ds in datasets:
            results.append({**base, "model": name, "features": "-", "train_s": 0.0, "dataset": ds,
                            **metrics(pred.where(F.col("dataset") == ds), spike_thr)})
    te_b.unpersist()

    specs = model_specs(a.gbt_iter)
    for key in (a.models or "lr,lr_log,gbt_log").replace("+", ",").split(","):
        label, kind, mk = specs[key]
        rows, _, pred = fit_eval(key, label, cols, mk(), tr, te, n_tr, n_te, base, spike_thr, by_dataset=True)
        results += rows
        pred.unpersist()
    tr.unpersist(); te.unpersist()
    return results


def main():
    a = parse()
    spark = SparkSession.builder.appName(f"InferFlow-{a.tag}").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    sc = spark.sparkContext
    report = {"tag": a.tag, "task": a.task, "workers": a.workers, "res": a.res, "horizon": a.horizon,
              "label_window": a.label_window, "with_bgp3": a.with_bgp3, "gbt_iter": a.gbt_iter,
              "default_parallelism": sc.defaultParallelism, "spark": spark.version, "timings": {}}
    T = report["timings"]
    t_start = time.perf_counter()

    # ---- 1. ETL + verification counts --------------------------------------------------
    raw = load_raw(spark, a.input, a.with_bgp3)
    if a.task == "series":
        raw = raw.drop("log_type", "session")   # the series task never reads them
    raw = raw.cache()
    counts, T["etl_read_count_s"] = timed(lambda: {r["dataset"]: r["count"] for r in raw.groupBy("dataset").count().collect()})
    report["raw_rows"] = counts
    report["raw_rows_total"] = sum(counts.values())
    T["etl_rows_per_s"] = report["raw_rows_total"] / T["etl_read_count_s"]

    results = (run_series if a.task == "series" else run_requests)(spark, a, raw, report, T)
    # request rows repeat per dataset with the same train_s: count each fit once
    T["train_s"] = sum(r.get("train_s", 0) for r in results if a.task == "series" or r["dataset"] == "all")
    report["results"] = results
    T["total_s"] = time.perf_counter() - t_start
    js = json.dumps(report, indent=2, default=str)
    print(js)
    if a.output.startswith("s3"):
        spark.sparkContext.parallelize([js], 1).saveAsTextFile(f"{a.output}/report_{a.tag}_{int(time.time())}")
    else:   # local: plain file (Hadoop's text writer needs winutils on Windows)
        os.makedirs(a.output, exist_ok=True)
        with open(os.path.join(a.output, f"report_{a.tag}.json"), "w") as f:
            f.write(js)
    spark.stop()


if __name__ == "__main__":
    main()
