"""Distributed LSTM training: Spark builds the sequences, TorchDistributor runs PyTorch DDP.

Division of labour (answers "where do RDDs/DataFrames and the DL library meet?"):
  Spark DataFrame   per-minute series -> L lagged log-features per row (Window.lag), label
                    log1p(tok at t+h) via lead, chronological 70/15/15 split, train-only mean/std
                    (one aggregation), written as Parquet shards: one row = one training sequence.
  TorchDistributor  launches N PyTorch processes (torchrun under Spark barrier mode: on Spark
                    executors on EMR, as local processes on a laptop); each rank reads its own
                    subset of shards, wraps the same 2-layer LSTM as lstm_forecast.py in
                    DistributedDataParallel, and gradients are all-reduced (gloo on CPU, NCCL on GPU).
  Driver            rank 0 returns the test metrics; the driver records wall time per N.

  python src/lstm_distributed.py --series out/local/series_res60 --dataset azure_code --procs 1 2 4
  (EMR)  spark-submit src/lstm_distributed.py --series s3://.../series_res60 --procs 2 4 8 --no-local
"""
import argparse
import json
import os
import time

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

FEATS = ["tok", "req", "in_tok", "out_tok"]


def build_sequences(spark, series, dataset, L, h, out):
    s = spark.read.parquet(series).where(F.col("dataset") == dataset)
    w = Window.partitionBy("dataset").orderBy("b")
    sec = (F.col("b") * 60) % 86400
    s = s.select("dataset", "b", *[F.log1p(F.col(c).cast("double")).alias(c) for c in FEATS],
                 F.sin(2 * 3.141592653589793 * sec / 86400).alias("sin"),
                 F.cos(2 * 3.141592653589793 * sec / 86400).alias("cos"),
                 F.log1p(F.lead("tok", h).over(w).cast("double")).alias("y"),
                 F.lead("tok", h).over(w).alias("label"))
    cols = FEATS + ["sin", "cos"]
    lags = [F.lag(c, k).over(w).alias(f"{c}_{k}") for k in range(L - 1, -1, -1) for c in cols]
    seq = s.select("b", "y", "label", *lags).dropna()
    lo, hi = seq.agg(F.min("b"), F.max("b")).first()
    seq = seq.withColumn("pos", (F.col("b") - lo) / (hi - lo))
    seq = seq.withColumn("split", F.when(F.col("pos") < 0.70, "train").when(F.col("pos") < 0.85, "val").otherwise("test"))
    tr = seq.where("split = 'train'")
    stats = tr.agg(*[F.mean(f"{c}_0").alias(f"m_{c}") for c in cols], *[F.stddev(f"{c}_0").alias(f"s_{c}") for c in cols],
                   F.mean("y").alias("ym"), F.stddev("y").alias("ys")).first().asDict()
    norm = [((F.col(f"{c}_{k}") - stats[f"m_{c}"]) / (stats[f"s_{c}"] + 1e-6)).cast("float").alias(f"{c}_{k}")
            for k in range(L - 1, -1, -1) for c in cols]
    seq = seq.select("b", "split", "label", ((F.col("y") - stats["ym"]) / stats["ys"]).cast("float").alias("y"), *norm)
    seq.repartition(16).write.mode("overwrite").partitionBy("split").parquet(out)
    return stats, len(cols)


def train_fn(path, L, d, epochs, batch, quantile, ym, ys, seed, init=None, rank=None, world=None):
    import numpy as np
    import pandas as pd
    import torch
    import torch.distributed as dist
    from torch import nn
    from torch.nn.parallel import DistributedDataParallel as DDP

    if init:   # explicit rendezvous (Windows spawn launcher)
        dist.init_process_group("gloo", init_method=init, rank=rank, world_size=world)
    else:      # torchrun (TorchDistributor) provides MASTER_ADDR/PORT, RANK, WORLD_SIZE
        dist.init_process_group("gloo")
    rank, world = dist.get_rank(), dist.get_world_size()
    torch.manual_seed(seed); torch.set_num_threads(max(1, (os.cpu_count() or 4) // world))

    import pyarrow.fs as pafs
    import pyarrow.parquet as pq
    if "://" in path:     # s3://... on EMR (instance role credentials)
        fsys, base = pafs.FileSystem.from_uri(path.replace("s3a://", "s3://"))
    else:
        fsys, base = pafs.LocalFileSystem(), os.path.abspath(path)

    def read(split, shard):
        info = fsys.get_file_info(pafs.FileSelector(f"{base}/split={split}"))
        fs = sorted(i.path for i in info if i.path.endswith(".parquet"))
        fs = fs[rank::world] if shard else fs
        df = pd.concat([pq.read_table(f, filesystem=fsys).to_pandas() for f in fs]) if fs else pd.DataFrame()
        X = df.drop(columns=["b", "y", "label"]).to_numpy(np.float32).reshape(len(df), L, d)
        return torch.tensor(X), torch.tensor(df.y.to_numpy(np.float32)), df.label.to_numpy(np.float64)

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.lstm = nn.LSTM(d, 64, num_layers=2, batch_first=True, dropout=0.1)
            self.head = nn.Sequential(nn.Linear(64, 32), nn.ReLU(), nn.Linear(32, 1))

        def forward(self, x):
            o, _ = self.lstm(x)
            return self.head(o[:, -1]).squeeze(-1)

    Xtr, ytr, _ = read("train", shard=True)
    net = DDP(Net())
    opt = torch.optim.AdamW(net.parameters(), lr=2e-3 * world ** 0.5, weight_decay=1e-4)
    q = quantile
    loss_fn = nn.MSELoss() if q is None else (lambda p, t: torch.mean(torch.maximum(q * (t - p), (q - 1) * (t - p))))
    # equal step counts on every rank (DDP all-reduce needs them in lock-step)
    n = torch.tensor([len(ytr)]); dist.all_reduce(n, op=dist.ReduceOp.MIN); n = int(n)
    t0 = time.perf_counter()
    for ep in range(epochs):
        perm = torch.randperm(len(ytr))[:n]
        for i in range(0, n, batch):
            bi = perm[i:i + batch]
            opt.zero_grad(); l = loss_fn(net(Xtr[bi]), ytr[bi]); l.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0); opt.step()
    dist.barrier()
    train_s = time.perf_counter() - t0
    out = None
    if rank == 0:
        Xte, _, lab = read("test", shard=False)
        with torch.no_grad():
            pr = np.expm1(net.module(Xte).numpy() * ys + ym).clip(min=0)
        e = pr - lab
        out = {"train_s": train_s, "world": world, "n_train_total": n * world, "n_test": len(lab),
               "mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean())),
               "coverage": float((pr >= lab).mean())}
    dist.destroy_process_group()
    return out


def _spawn_entry(rank, world, init, targs, outf):
    r = train_fn(*targs, init=init, rank=rank, world=world)
    if rank == 0:
        with open(outf, "w") as fh:
            json.dump(r, fh)


def spawn_local(n, targs):
    import socket
    import tempfile
    import torch.multiprocessing as mp
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0)); port = sk.getsockname()[1]
    outf = os.path.join(tempfile.mkdtemp(), "r.json")
    mp.spawn(_spawn_entry, args=(n, f"tcp://127.0.0.1:{port}?use_libuv=0", targs, outf), nprocs=n, join=True)
    return json.load(open(outf))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--series", default="out/local/series_res60")
    p.add_argument("--dataset", default="azure_code")
    p.add_argument("--work", default="out/local/lstm_seq")
    p.add_argument("--lookback", type=int, default=30)
    p.add_argument("--horizon", type=int, default=3)
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--batch", type=int, default=256)
    p.add_argument("--quantile", type=float, default=None)
    p.add_argument("--procs", type=int, nargs="+", default=[1, 2, 4])
    p.add_argument("--no-local", action="store_true", help="run DDP ranks on Spark executors (cluster)")
    p.add_argument("--out", default="out/local/lstm_distributed.json")
    a = p.parse_args()

    if os.name == "nt":
        os.environ.setdefault("USE_LIBUV", "0")   # Windows PyTorch wheels ship without libuv (torchrun store)
    spark = SparkSession.builder.appName("InferFlow-LSTM-DDP").getOrCreate()
    from pyspark.ml.torch.distributor import TorchDistributor
    t0 = time.perf_counter()
    work = os.path.abspath(a.work) if "://" not in a.work else a.work
    stats, d = build_sequences(spark, a.series, a.dataset, a.lookback, a.horizon, work)
    prep_s = time.perf_counter() - t0
    print(f"Spark sequence build: {prep_s:.1f}s -> {work}", flush=True)
    runs = []
    for n in a.procs:
        t1 = time.perf_counter()
        targs = (work, a.lookback, d, a.epochs, a.batch, a.quantile, stats["ym"], stats["ys"], 7)
        if os.name == "nt" and not a.no_local:
            r = spawn_local(n, targs)   # torchrun is broken in Windows PyTorch wheels (no libuv)
        else:
            r = TorchDistributor(num_processes=n, local_mode=not a.no_local, use_gpu=False).run(train_fn, *targs)
        r["launcher"] = "mp.spawn" if os.name == "nt" and not a.no_local else "TorchDistributor"
        r.update({"procs": n, "wall_s": time.perf_counter() - t1})
        runs.append(r)
        print(json.dumps(r), flush=True)
    base = runs[0]["train_s"]
    for r in runs:
        r["speedup"] = base / r["train_s"]
    res = {"dataset": a.dataset, "lookback": a.lookback, "horizon": a.horizon, "epochs": a.epochs,
           "quantile": a.quantile, "spark_prep_s": prep_s, "local_mode": not a.no_local,
           "spark": spark.version, "runs": runs}
    if "://" in a.out:
        import pyarrow.fs as pafs
        fsys, key = pafs.FileSystem.from_uri(a.out)
        with fsys.open_output_stream(key) as fh:
            fh.write(json.dumps(res, indent=2).encode())
    else:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "w") as fh:
            json.dump(res, fh, indent=2)
    print(json.dumps({k: v for k, v in res.items() if k != "runs"}, indent=2))


if __name__ == "__main__":
    main()
