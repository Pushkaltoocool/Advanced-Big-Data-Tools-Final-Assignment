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


def parse():
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, help="dir holding BurstGPT_*.csv and AzureLLMInferenceTrace_*.csv")
    p.add_argument("--output", required=True)
    p.add_argument("--res", type=int, default=60, help="bucket size in seconds")
    p.add_argument("--horizon", type=int, default=3, help="forecast horizon in buckets")
    p.add_argument("--models", default="lr,rf,gbt,gbt_req,lr_log,rf_log,gbt_log")
    p.add_argument("--datasets", default="burstgpt,azure_code,azure_conv")
    p.add_argument("--tag", default="run")
    p.add_argument("--workers", type=int, default=0, help="core nodes, recorded only")
    p.add_argument("--save-preds", action="store_true")
    return p.parse_args()


def timed(fn):
    t0 = time.perf_counter()
    out = fn()
    return out, time.perf_counter() - t0


def load_raw(spark, src):
    """Unify both trace families into (dataset, ts, in_tok, out_tok, failed)."""
    bg = (spark.read.option("header", True).option("inferSchema", False)
          .csv([f"{src}/BurstGPT_1.csv", f"{src}/BurstGPT_2.csv"]))
    bg = bg.select(
        F.lit("burstgpt").alias("dataset"),
        F.col("Timestamp").cast("double").alias("ts"),
        F.col("Request tokens").cast("long").alias("in_tok"),
        F.col("Response tokens").cast("long").alias("out_tok"),
        F.col("Model").alias("model"),
    )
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


def split(df):
    w = Window.partitionBy("dataset")
    pos = (F.col("b") - F.min("b").over(w)) / (F.max("b").over(w) - F.min("b").over(w))
    df = df.withColumn("pos", pos)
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


def main():
    a = parse()
    spark = SparkSession.builder.appName(f"InferFlow-{a.tag}").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    sc = spark.sparkContext
    report = {"tag": a.tag, "workers": a.workers, "res": a.res, "horizon": a.horizon,
              "default_parallelism": sc.defaultParallelism, "spark": spark.version, "timings": {}}
    T = report["timings"]
    t_start = time.perf_counter()

    # ---- 1. ETL + verification counts --------------------------------------------------
    raw = load_raw(spark, a.input).cache()
    counts, T["etl_read_count_s"] = timed(lambda: {r["dataset"]: r["count"] for r in raw.groupBy("dataset").count().collect()})
    report["raw_rows"] = counts
    report["raw_rows_total"] = sum(counts.values())
    T["etl_rows_per_s"] = report["raw_rows_total"] / T["etl_read_count_s"]

    # ---- 2. aggregate ---------------------------------------------------------------------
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
    feats = featurize(agg, a.res, a.horizon)
    feats = feats.repartition(max(8, sc.defaultParallelism), "dataset", "b").cache()
    n_feat, T["featurize_s"] = timed(feats.count)
    report["feature_rows"] = n_feat
    feats.write.mode("overwrite").parquet(f"{a.output}/features_res{a.res}_h{a.horizon}")

    tok_cols = [c for c in feats.columns if c.startswith("tok_")] + ["out_share", "tod_sin", "tod_cos", "dow", "fails", "gpt4"]
    req_cols = [c for c in feats.columns if c.startswith("req_")] + ["req", "tod_sin", "tod_cos", "dow"]
    full_cols = sorted(set(tok_cols + req_cols + ["tok", "req", "in_tok", "out_tok"]))
    report["n_features"] = {"token_aware": len(full_cols), "request_only": len(req_cols)}
    # log1p views of the count-valued features + label: load is heavy-tailed and shifts level
    lin = {"tod_sin", "tod_cos", "dow", "out_share"}
    log_cols = [c if c in lin else f"lg_{c}" for c in full_cols]
    for c in full_cols:
        if c not in lin:
            feats = feats.withColumn(f"lg_{c}", F.log1p(F.greatest(F.col(c).cast("double"), F.lit(0.0))))
    feats = feats.withColumn("label_log", F.log1p(F.col("label")))

    train_all, val_all, test_all = split(feats)
    nparts = 2 * sc.defaultParallelism       # 2 tasks per core: scales with the worker count
    report["train_partitions"] = nparts
    results = []
    for ds in a.datasets.split(","):
        tr = train_all.where(F.col("dataset") == ds).repartition(nparts).cache()
        te = test_all.where(F.col("dataset") == ds).repartition(nparts).cache()
        n_tr, n_te = tr.count(), te.count()
        if n_tr == 0:
            continue
        spike_thr = tr.approxQuantile("label", [0.95], 0.001)[0]
        base = {"dataset": ds, "n_train": n_tr, "n_test": n_te, "spike_thr_p95": spike_thr}

        # baselines need no training
        for name, col in [("persistence", "tok"), ("seasonal_naive", "tok_day")]:
            pred = te.withColumn("prediction", F.col(col).cast("double"))
            m, t_inf = timed(lambda: metrics(pred, spike_thr))
            results.append({**base, "model": name, "features": "-", "train_s": 0.0, **m})

        specs = {
            "lr": ("Linear Regression", full_cols, LinearRegression(maxIter=50, regParam=0.01, elasticNetParam=0.0)),
            "rf": ("Random Forest", full_cols, RandomForestRegressor(numTrees=60, maxDepth=10, subsamplingRate=0.8, seed=7)),
            "gbt": ("GBT", full_cols, GBTRegressor(maxIter=60, maxDepth=6, stepSize=0.1, seed=7)),
            "gbt_req": ("GBT", req_cols, GBTRegressor(maxIter=60, maxDepth=6, stepSize=0.1, seed=7)),
            "lr_log": ("Linear Regression", log_cols, LinearRegression(maxIter=50, regParam=0.01, labelCol="label_log", predictionCol="pred_log")),
            "rf_log": ("Random Forest", log_cols, RandomForestRegressor(numTrees=60, maxDepth=10, subsamplingRate=0.8, seed=7, labelCol="label_log", predictionCol="pred_log")),
            "gbt_log": ("GBT", log_cols, GBTRegressor(maxIter=60, maxDepth=6, stepSize=0.1, seed=7, labelCol="label_log", predictionCol="pred_log")),
        }
        for key in a.models.replace("+", ",").split(","):
            label, cols, est = specs[key]
            pipe = Pipeline(stages=[VectorAssembler(inputCols=cols, outputCol="features"), est])
            model, t_train = timed(lambda: pipe.fit(tr))
            pred = model.transform(te)
            if key.endswith("_log"):
                pred = pred.withColumn("prediction", F.greatest(F.expm1("pred_log"), F.lit(0.0)))
            pred = pred.cache()
            _, t_inf = timed(pred.count)          # forces inference over the whole test set
            m = metrics(pred, spike_thr)
            row = {**base, "model": label, "features": "request-only" if key == "gbt_req" else ("token-aware, log target" if key.endswith("_log") else "token-aware"),
                   "key": key, "train_s": t_train, "infer_s": t_inf, "infer_rows_per_s": n_te / t_inf,
                   "train_rows_per_s": n_tr / t_train, **m}
            results.append(row)
            print(json.dumps({k: row[k] for k in ("dataset", "model", "features", "mae", "rmse", "r2", "train_s")}, default=str))
            if a.save_preds and ds == "burstgpt" and key in ("lr", "rf", "gbt", "gbt_req", "lr_log", "rf_log", "gbt_log"):
                (pred.select("b", "tok", "label", "prediction").coalesce(1)
                 .write.mode("overwrite").option("header", True).csv(f"{a.output}/preds_{ds}_{key}"))
            pred.unpersist()
        tr.unpersist(); te.unpersist()

    report["results"] = results
    T["total_s"] = time.perf_counter() - t_start
    js = json.dumps(report, indent=2, default=str)
    print(js)
    spark.sparkContext.parallelize([js], 1).saveAsTextFile(f"{a.output}/report_{a.tag}_{int(time.time())}")
    if not a.output.startswith("s3"):
        os.makedirs(a.output, exist_ok=True)
        with open(os.path.join(a.output, f"report_{a.tag}.json"), "w") as f:
            f.write(js)
    spark.stop()


if __name__ == "__main__":
    main()
