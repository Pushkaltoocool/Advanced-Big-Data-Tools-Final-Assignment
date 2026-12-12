# InferFlow: Forecasting LLM Token Load for Predictive GPU Autoscaling

Final project, *Advanced Big Data Tools*, Woosong University, Group 03.

InferFlow forecasts per-minute LLM token load and uses the forecasts to autoscale GPU inference replicas. A PySpark pipeline (run locally and on AWS EMR) turns 54,739,888 public LLM requests from the BurstGPT v2.0 and Azure LLM Inference 2024 traces into zero-filled per-minute series, builds leakage-safe features under a strictly chronological 70/15/15 split, and trains Spark MLlib models (Linear Regression, Random Forest, GBT) against persistence and seasonal-naive baselines. A PyTorch LSTM is trained on the same Spark-built series, either with a mean (MSE) objective or as a 0.9-quantile forecaster with the pinball loss, and can also be trained data-parallel through Spark's TorchDistributor. The forecasts drive a trace-driven autoscaling simulator that compares reactive, predictive (mean and q0.9) and hybrid `max(reactive, q90)` policies, and a closed-loop trace-replay controller validates the policies against real Qwen3.5-9B replicas served by vLLM on EC2 GPU instances (or llama.cpp locally).

---

## Contents

1. [Repository layout](#1-repository-layout)
2. [Datasets](#2-datasets)
3. [Dependencies and setup](#3-dependencies-and-setup)
4. [Reproducing the experiments](#4-reproducing-the-experiments)
5. [Key results](#5-key-results)
6. [Team and contributions](#6-team-and-contributions)

All commands are run from the repository root. Shell snippets use `bash` syntax (Linux, macOS, or Git Bash / WSL on Windows); the AWS scripts require `bash`.

---

## 1. Repository layout

```
.
├── README.md                     this file
├── requirements.txt              Python dependencies
├── src/
│   ├── inferflow_spark.py        Spark ETL, aggregation, features, split, MLlib models, report (local and EMR)
│   ├── lstm_forecast.py          PyTorch LSTM on the Spark-built series; mean or quantile (pinball) loss; --save-model
│   ├── lstm_distributed.py       Spark builds LSTM sequences, TorchDistributor runs PyTorch DDP (mp.spawn on Windows)
│   ├── simulate_autoscaling.py   BurstGPT simulator: static / reactive / predictive (MLlib + LSTM) / oracle
│   ├── simulate_policies.py      Any trace: reactive / LSTM mean / LSTM q90 / hybrid max(reactive, q90) / oracle
│   ├── experiments/
│   │   ├── quantile_sweep.py     Quantile sweep q = 0.5–0.99: SLO/cost frontier, coverage, leakage-free choice of q
│   │   ├── capacity_model.py     Prefill/decode capacity model fitted on a measured (input, output) grid; figure
│   │   └── replay_timeline.py    Per-minute load, ready capacity and p95 TTFT of two replays (figure)
│   ├── serving/
│   │   ├── loadgen.py            Concurrency sweep against an OpenAI-compatible server; capacity at SLO
│   │   ├── replay.py             Closed-loop trace replay with an autoscaling policy (backends: fake, url, ec2, proc)
│   │   ├── dashboard.py          Live web dashboard for replay runs (FastAPI)
│   │   └── demo.py               Presentation demo launcher (playback or --live)
│   └── figures/
│       ├── make_figures.py       Figures from the result files (split, accuracy, forecast, scaling, simulation, bigscale)
│       └── architecture.py       AWS architecture diagram
├── aws/
│   ├── bootstrap.sh              EMR bootstrap action (installs numpy)
│   ├── emr_benchmark.sh          Per-minute scaling study: launch / run <N> <cluster-id> / terminate
│   ├── orchestrate.sh            Runs w2, w4 and the accuracy run (acc_w4) on an existing cluster, syncs, terminates
│   ├── finish.sh                 Waits for all steps, syncs results, terminates a cluster
│   ├── run_final.sh              Per-request + per-second runs (all four traces) at 1, 2, 4 workers on one cluster
│   ├── run_unattended.sh         One self-terminating cluster of N workers with per-step time caps
│   ├── run_sequence.sh           Runs run_unattended.sh for several worker counts in sequence, with one retry
│   ├── scale_356.sh              Waits for the w3/w5 clusters, launches w6, syncs results
│   ├── run_lstm_ddp.sh           Distributed LSTM (TorchDistributor) on a self-terminating EMR cluster
│   └── gpu/
│       ├── gpu.sh                EC2 GPU replicas: launch, wait, bake AMI, clone, cold-start timing, list/stop/terminate
│       ├── setup_replica.sh      EC2 user-data: vLLM + Qwen3.5-9B (FP8) + llama.cpp CUDA build + Q4_K_M GGUF
│       ├── bench.sh              On an instance: capacity profile, process cold starts, LSTM GPU vs CPU
│       └── gap_bench.sh          On an instance: quantile-sweep LSTM training and the capacity grid
├── out/                          Committed results (the directory is git-ignored; new outputs are not tracked)
│   ├── emr/w1, w2, w4/           Per-minute scaling reports (3 repeats per worker count)
│   ├── emr/acc/                  Accuracy run on 4 workers (all model variants) + simulation.json
│   ├── emr/final/                Per-request (req_wN) and per-second (sec_wN) scale-out reports
│   ├── emr_steps.tsv, emr_final_steps.tsv, emr_scaling_median.csv
│   ├── local/                    LSTM results (mean/q90), policy simulations, distributed-LSTM runs
│   └── serving/                  Load-generator profiles (laptop CPU and iGPU, llama.cpp)
├── figures/                      Generated PNG figures
├── paper/ieee_draft_outline.md   IEEE paper draft
├── presentation/SCRIPT.md        Progress-review talk script
└── *.pptx, *.pdf                 Course slides and instructor comments
```

---

## 2. Datasets

Both traces are public. Download the CSV files and place them, unchanged, in `data/raw/` (git-ignored):

| File | Source | Rows (requests) | Dataset name in the pipeline |
|---|---|---:|---|
| `BurstGPT_1.csv` | BurstGPT v2.0, https://github.com/HPMLL/BurstGPT (Releases) | 5,288,173 (files 1 and 2 together) | `burstgpt` |
| `BurstGPT_2.csv` | same | (included above) | `burstgpt` |
| `BurstGPT_3.csv` | same | 5,344,021 | `burstgpt_late` (only with `--with-bgp3`) |
| `AzureLLMInferenceTrace_code_1week.csv` | Azure LLM Inference Trace 2024, https://github.com/Azure/AzurePublicDataset | 16,803,695 | `azure_code` |
| `AzureLLMInferenceTrace_conv_1week.csv` | same | 27,303,999 | `azure_conv` |
| **Total** | | **54,739,888** | |

Row counts are the values the Spark job verifies and records under `raw_rows` in every report (e.g. `out/emr/final/req_w1/.../part-00000`). Without `BurstGPT_3.csv` (the default, used for the per-minute accuracy and scaling runs) the total is 49,395,867 requests, about 2.0 GB of CSV.

Notes on the traces, as used by `src/inferflow_spark.py`:

- BurstGPT files 1–2 cover 121 days with relative timestamps (columns `Timestamp`, `Model`, `Request tokens`, `Response tokens`, `Log Type`); failed requests have 0 response tokens. `BurstGPT_3.csv` covers days 225–335 of the same clock and adds `Session ID`; because of the gap it is treated as a separate series.
- The Azure files cover one week each, with absolute timestamps (`TIMESTAMP`, `ContextTokens`, `GeneratedTokens`).

Expected layout:

```
data/raw/
├── BurstGPT_1.csv
├── BurstGPT_2.csv
├── BurstGPT_3.csv
├── AzureLLMInferenceTrace_code_1week.csv
└── AzureLLMInferenceTrace_conv_1week.csv
```

**S3 layout used on AWS** (region `ap-northeast-2`). The EMR scripts read and write under one prefix:

```
s3://<bucket>/inferflow/
├── raw/            the five CSV files above, unchanged
├── code/           inferflow_spark.py, lstm_distributed.py, bootstrap scripts (uploaded by the scripts)
├── out/            w1/, w2/, w4/, acc/, final/req_wN/, final/sec_wN/, lstm_seq/, lstm_ddp/
└── emr-logs/       EMR cluster logs
```

Upload the raw data once:

```bash
aws s3 cp data/raw/ s3://<bucket>/inferflow/raw/ --recursive --region ap-northeast-2
```

---

## 3. Dependencies and setup

| Component | Needed for |
|---|---|
| Python 3.10+ | everything |
| Java 17 (`JAVA_HOME` set) | local Spark (`inferflow_spark.py`, `lstm_distributed.py`) |
| Python packages in `requirements.txt`: pyspark, numpy, pandas, pyarrow, torch, matplotlib, aiohttp, fastapi, uvicorn, boto3 | see comments in the file |
| AWS CLI v2, configured credentials, `bash` | EMR runs (`aws/*.sh`) and GPU replicas (`aws/gpu/gpu.sh`) |
| llama.cpp (`llama-server`) and/or vLLM | serving profiling and replay against real models |
| Optional: `diagrams`, `pillow` | `src/figures/architecture.py` only |

```bash
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
java -version                        # must report 17
```

On Windows, local Spark also needs `HADOOP_HOME` pointing to a directory with `bin\winutils.exe` matching the Hadoop version of your pyspark build in order to write Parquet. The recorded local runs used pyspark 4.2.0 on an 8-thread laptop; EMR used release `emr-7.12.0` (Spark 3.5.6).

---

## 4. Reproducing the experiments

Outputs go to `out/local/` (local runs), `out/serving/` (serving) and `s3://<bucket>/inferflow/out/` (EMR, synced to `out/emr/` by the scripts). Step (a) must run first: every later local step reads the series and features it writes.

### (a) Local Spark pipeline: ETL, features, MLlib

```bash
spark-submit --master "local[8]" --driver-memory 12g \
  src/inferflow_spark.py --input data/raw --output out/local --horizon 3 --tag local8 --save-preds
```

`--driver-memory` is a suggestion; adjust to your machine. This reads `BurstGPT_1/2.csv` and both Azure files, verifies row counts, builds 60 s buckets, 41 token-aware and 16 request-only features, splits each dataset 70/15/15 by time and trains persistence, seasonal naive, `lr`, `rf`, `gbt`, `gbt_req`, `lr_log`, `rf_log`, `gbt_log`. It writes:

- `out/local/series_res60/` per-minute series (input to the LSTM, simulators, replay, figures)
- `out/local/features_res60_h3/` feature table with labels
- `out/local/report_local8.json` metrics and stage timings
- `out/local/preds_burstgpt_<model>/` test-window predictions for BurstGPT (with `--save-preds`; used by `simulate_autoscaling.py`)

All options of `inferflow_spark.py`:

| Option | Default | Meaning |
|---|---|---|
| `--input` | required | directory (or `s3://` prefix) holding the CSV files |
| `--output` | required | output directory or `s3://` prefix |
| `--res` | 60 | bucket size in seconds |
| `--horizon` | 3 | forecast horizon in buckets |
| `--task` | `series` | `series` (time series) or `requests` (one row per request, predicts its output tokens) |
| `--models` | all series variants / `lr,lr_log,gbt_log` for requests | comma- or `+`-separated: `lr, rf, gbt, gbt_req, lr_log, rf_log, gbt_log` |
| `--datasets` | all loaded | comma-separated subset, e.g. `burstgpt,azure_code` |
| `--with-bgp3` | off | also read `BurstGPT_3.csv` as `burstgpt_late` |
| `--label-window` | 1 | label = token sum over this many buckets ending at t+h |
| `--chunk` | 21600 | seconds per time chunk for fine-resolution windows |
| `--gbt-iter` | 60 | GBT rounds |
| `--tag` | `run` | run name used in the report file name |
| `--workers` | 0 | number of core workers, recorded in the report only |
| `--save-preds` | off | write BurstGPT test predictions per model |

The two scale-out tasks (run on EMR in step (e)) can also be run locally on all 54.7M requests, if memory permits:

```bash
# one row per request (~38M training rows)
spark-submit --master "local[8]" --driver-memory 12g src/inferflow_spark.py --input data/raw --output out/local_req \
  --with-bgp3 --task requests --models lr+lr_log+gbt_log --tag req_local
# per-second series; label = tokens in the 60 s ending 3 min ahead
spark-submit --master "local[8]" --driver-memory 12g src/inferflow_spark.py --input data/raw --output out/local_sec \
  --with-bgp3 --task series --res 1 --horizon 180 --label-window 60 --models lr+lr_log+gbt_log --tag sec_local
```

### (b) LSTM: mean and quantile forecasts

`lstm_forecast.py` reads `out/local/series_res60/` and `out/local/features_res60_h<h>/` (if that table does not exist it derives the label from the series with the same definition). The committed results used a 30-minute look-back and 30 epochs; these differ from the script defaults (`--lookback 60`, `--epochs 12`) and must be passed explicitly:

```bash
for ds in burstgpt azure_code azure_conv; do
  python src/lstm_forecast.py --out out/local --dataset $ds --horizon 3 --lookback 30 --epochs 30
  python src/lstm_forecast.py --out out/local --dataset $ds --horizon 3 --lookback 30 --epochs 30 --quantile 0.9
done
# 6-minute horizon (Azure code)
python src/lstm_forecast.py --out out/local --dataset azure_code --horizon 6 --lookback 30 --epochs 30
python src/lstm_forecast.py --out out/local --dataset azure_code --horizon 6 --lookback 30 --epochs 30 --quantile 0.9
# model used online by the replay controller (step g)
python src/lstm_forecast.py --out out/local --dataset azure_code --horizon 3 --lookback 30 --epochs 30 --quantile 0.9 --save-model
```

Options: `--out` (default `out/local`), `--res` (60), `--horizon` (3), `--dataset` (`burstgpt`), `--lookback` (60), `--epochs` (12), `--threads` (8), `--batch` (1024), `--quantile` (none = MSE; e.g. `0.9` = pinball loss), `--device` (`cpu` or `cuda`), `--save-model`.

Outputs per run, in `--out`:

- `lstm_<dataset>_h<h>[_q90][_cuda].json` metrics (MAE, RMSE, R², spike MAE, spike under-prediction, coverage, timings)
- `preds_<dataset>_lstm[_q90][_h<h>].csv` test-window predictions (the `_h<h>` suffix is omitted for h = 3)
- with `--save-model`: `model_<dataset>_lstm[_q90]_h<h>.pt` (weights and scalers), e.g. `model_azure_code_lstm_q90_h3.pt`

### (c) Distributed LSTM: Spark + TorchDistributor

Spark builds one row per training sequence (lags via window functions, train-only normalisation), writes Parquet shards to `--work`, and PyTorch DDP (gloo backend) trains the same 2-layer LSTM at each process count in `--procs`.

```bash
python src/lstm_distributed.py --series out/local/series_res60 --dataset azure_code --procs 1 2 4 \
  --out out/local/lstm_distributed_azure_code.json
```

Options: `--series` (`out/local/series_res60`), `--dataset` (`azure_code`), `--work` (`out/local/lstm_seq`), `--lookback` (30), `--horizon` (3), `--epochs` (30), `--batch` (256), `--quantile` (none), `--procs` (1 2 4), `--no-local` (run ranks on Spark executors; cluster only), `--out` (`out/local/lstm_distributed.json`).

Windows: `torchrun`, which TorchDistributor uses in local mode, does not work with the Windows PyTorch wheels (built without libuv). On Windows the script therefore sets `USE_LIBUV=0` and launches the ranks with `torch.multiprocessing.spawn` and an explicit TCP rendezvous instead; the result records `"launcher": "mp.spawn"`. On Linux/macOS and on EMR it uses `TorchDistributor` (`"launcher": "TorchDistributor"`).

On EMR (4 m5.xlarge spot workers, DDP at 1, 2, 4, 8 processes; reads `s3://<bucket>/inferflow/out/acc/series_res60`, so run the accuracy step of (e) first):

```bash
bash aws/run_lstm_ddp.sh 4                  # env: CORE_BID (default 0.25), PROCS (default "1 2 4 8")
aws s3 cp s3://<bucket>/inferflow/out/lstm_ddp/lstm_ddp_w4.json out/emr/ --region ap-northeast-2
```

### (d) Autoscaling policy simulation

**All traces, LSTM-based policies** (`simulate_policies.py`). Needs `preds_<dataset>_lstm[_h<h>].csv` and `preds_<dataset>_lstm_q90[_h<h>].csv` from step (b). The trace is scaled so its test-window peak needs `--peak-replicas` replicas; with no `--cap`/`--profile` the capacity is normalised to 1.0 (the committed runs):

```bash
python src/simulate_policies.py --out out/local --dataset burstgpt   --horizon 3
python src/simulate_policies.py --out out/local --dataset azure_code --horizon 3
python src/simulate_policies.py --out out/local --dataset azure_conv --horizon 3
python src/simulate_policies.py --out out/local --dataset azure_code --horizon 6
```

Options: `--out` (`out/local`), `--dataset` (`azure_code`), `--horizon` (3), `--quantile` (90, as an integer percentile), `--headroom` (1.2), `--peak-replicas` (12), `--cap` (tokens/min per replica), `--profile` (a `loadgen.py` report; uses its `capacity_tok_per_min_at_slo`), `--price` (1.237 USD per replica-hour, g5.xlarge on-demand, Seoul). Output: `out/local/policies_<dataset>_h<h>.json`. Policies: reactive, predictive (LSTM mean), predictive (LSTM q90), hybrid `max(reactive, q90)`, oracle.

**BurstGPT, all MLlib models** (`simulate_autoscaling.py`). Needs the `preds_burstgpt_<model>/` directories written with `--save-preds` (step (a), or the EMR accuracy run synced to `out/emr/acc/`) and `preds_burstgpt_lstm.csv`. The committed `out/emr/acc/simulation.json` corresponds to:

```bash
python src/simulate_autoscaling.py --out out/emr/acc --series out/local \
  --lstm out/local/preds_burstgpt_lstm.csv --cap 20000 --headroom 1.2
```

Options: `--out` (directory with `preds_burstgpt_*`; also the output directory), `--cap` (20000 tokens/min per replica), `--lstm` (`out/local/preds_burstgpt_lstm.csv`), `--series` (directory containing `series_res60/`), `--headroom` (1.2). Output: `<out>/simulation.json`.

### (e) AWS EMR scaling runs

Prerequisites: AWS CLI v2 with credentials, EMR default roles (`aws emr create-default-roles`), a default VPC with a default subnet, the raw data in `s3://<bucket>/inferflow/raw/`, and `bash`. All scripts use region `ap-northeast-2`, release `emr-7.12.0`, and `m5.xlarge` for the primary and core nodes (2 executors x 2 cores x 4500 MB per worker, dynamic allocation off). **The bucket name is hard-coded in each script on the `BUCKET=` line; change it to your own bucket before running.**

**Cost and safety.** These scripts create billable resources. `emr_benchmark.sh launch` sets an idle auto-termination policy of 2400 s. `run_unattended.sh` and `run_lstm_ddp.sh` create clusters with `--auto-terminate` (the cluster terminates after its last step) and wrap each step in `timeout` (`REQ_CAP=5400`, `SEC_CAP=2400` seconds; 3600 s for the DDP step), so cost is bounded by start-up time plus the sum of the caps. `run_final.sh` terminates its cluster when done or after `MAX_H` hours (default 6). Spot core workers (`CORE_BID`) can be reclaimed; the per-minute study (ten runs on spot workers) cost about USD 1.50 in total. Check the EMR console after each run, and terminate stray clusters with `bash aws/emr_benchmark.sh terminate <cluster-id>`.

**Per-minute strong scaling (1, 2, 4 workers, 3 repeats each) and the accuracy run** (`out/emr/w1`, `w2`, `w4`, `acc`):

```bash
bash aws/emr_benchmark.sh launch                 # prints the cluster id; 1 core worker; CORE_BID default 0.25 (spot)
bash aws/emr_benchmark.sh run 1 <cluster-id>     # 3 repeats (REPS="1 2 3"), models lr+rf+gbt+gbt_req
bash aws/orchestrate.sh <cluster-id>             # waits, runs w2 and w4, then acc_w4 (all variants, --save-preds),
                                                 # writes out/emr_steps.tsv, syncs to out/emr/, terminates
```

`aws/finish.sh <cluster-id>` waits for the remaining steps, syncs and terminates a cluster if a run has to be finished by hand.

**Scale-out on all 54.7M requests** (per-request model and per-second series, `--with-bgp3`; `out/emr/final/`):

```bash
# 1, 2 and 4 workers on one cluster (on-demand core workers), REPS=1, MAX_H=6, GBT_ITER=60
bash aws/run_final.sh                            # or: bash aws/run_final.sh <existing-cluster-id>

# one self-terminating cluster per worker count
bash aws/run_unattended.sh 4                     # both steps (TASKS="req sec") on 4 workers
CORE_BID=0.25 AZ=ap-northeast-2a bash aws/run_unattended.sh 5
TASKS=req bash aws/run_unattended.sh 3           # only the per-request step

# several worker counts one after another, one retry each if spot workers are reclaimed, then sync
bash aws/run_sequence.sh 6 3
WAIT_FOR=<cluster-id> bash aws/run_sequence.sh 6 # first wait until that cluster has terminated (spot vCPU quota)

# wait for running w3 and w5 clusters, then launch w6 and sync
bash aws/scale_356.sh <cid-w3> <cid-w5>
```

Environment variables:

| Variable | Script(s) | Default | Meaning |
|---|---|---|---|
| `CORE_BID` | `run_unattended.sh` | `ondemand` | spot bid (USD/h) for core workers, or `ondemand` |
| `CORE_BID` | `run_sequence.sh`, `scale_356.sh`, `emr_benchmark.sh`, `run_lstm_ddp.sh` | `0.25` | same; passed through to `run_unattended.sh` by the first two |
| `AZ` | `run_unattended.sh` | `ap-northeast-2a` | availability zone of the default subnet (spot reclaims were frequent in `ap-northeast-2b`) |
| `TASKS` | `run_unattended.sh` | `"req sec"` | which steps to submit: `req`, `sec` or both |
| `REQ_CAP`, `SEC_CAP` | `run_unattended.sh` | 5400, 2400 | per-step time cap in seconds |
| `GBT_ITER` | `run_unattended.sh`, `run_final.sh` | 60 | GBT rounds |
| `WAIT_FOR` | `run_sequence.sh` | unset | cluster id to wait for before launching |
| `REPS` | `emr_benchmark.sh` (`"1 2 3"`), `run_final.sh` (1) | see left | repeats per worker count |
| `MAX_H` | `run_final.sh` | 6 | hard time cap in hours |
| `PROCS` | `run_lstm_ddp.sh` | `"1 2 4 8"` | DDP process counts |

Results sync to `out/emr/` (`aws s3 sync`, excluding the large `series_res*` and `features_res*` tables, which stay in S3), and step timings to `out/emr_steps.tsv` / `out/emr_final_steps.tsv`.

#### Spark UI / CloudWatch evidence and the performance table

EMR keeps the Spark UI of a terminated cluster for 30 days (persistent application UI). These scripts read it after the runs:

```bash
# every inferflow-* cluster of the last 30 days: per-application executor run/CPU/GC time, input, shuffle,
# memory/disk spill, peak executor heap (Spark history REST API) + core-node CPUUtilization (CloudWatch)
AWS_PROFILE=<profile> python aws/collect_spark_metrics.py            # -> out/emr/spark_metrics.csv, raw JSON in out/emr/sparkui/
# screenshots of real Spark UI pages (stages, jobs, environment, a stage's detail page)
AWS_PROFILE=<profile> python aws/spark_ui_snapshot.py <cluster-id> req_w1 figures/evidence/sparkui_req_w1 stages jobs "stages/stage/?id=24&attempt=0"
# time T_p, throughput N/T_p, speedup S_p, efficiency E_p = S_p/p, cost, resource metrics
python src/figures/emr_perf_table.py                                  # -> out/emr/perf_table.csv / .md
```

Cost is `(p + 1 primary) × T_p × (0.236 EC2 + 0.048 EMR)` USD/h, the on-demand m5.xlarge prices in Seoul from the AWS Price List API (spot workers were about 0.04–0.06 USD/h in Dec 2026). The raw Spark history JSON (81 MB) is kept in `s3://<bucket>/inferflow/evidence/sparkui/`.

### (f) Serving profiling with the load generator

`loadgen.py` runs a closed-loop concurrency sweep against any OpenAI-compatible server (`/v1/completions` with streaming, `/health`), records TTFT, TPOT and end-to-end latency, and reports the highest load whose p95 TTFT and p95 TPOT meet the SLO as `capacity_tok_per_min_at_slo`. That number is the per-replica capacity for `simulate_policies.py --profile` and `replay.py --cap`.

**llama.cpp (laptop).** Start `llama-server` with the Qwen3.5-9B Q4_K_M GGUF (`unsloth/Qwen3.5-9B-GGUF`, file `Qwen3.5-9B-Q4_K_M.gguf` on Hugging Face), for example `llama-server -m Qwen3.5-9B-Q4_K_M.gguf --port 8080`, then:

```bash
python src/serving/loadgen.py --url http://127.0.0.1:8080 --label laptop-cpu-llamacpp-q4km \
  --conc 1 2 4 --duration 60 --in-tok 256 --out-tok 64 --hw "<hardware description>"
```

(The committed laptop profiles in `out/serving/` used `--in-tok 256 --out-tok 64 --duration 60` with concurrency 1, 2, 4 on CPU and 1, 2 on the integrated GPU; neither met the default SLO at any level, so their capacity at SLO is 0.)

**vLLM (EC2 GPU replica from step (h)).** vLLM requires the model name; the replicas serve it as `qwen3.5-9b` on port 8000:

```bash
python src/serving/loadgen.py --url http://<replica-address>:8000 --model qwen3.5-9b \
  --label g6.xlarge-L4-vllm-fp8 --conc 1 2 4 8 16 32 --duration 60 --in-tok 512 --out-tok 128
```

Options: `--url` (required), `--model`, `--label` (required; output name), `--conc` (1 2 4 8 16 32), `--duration` (60 s per level), `--in-tok` (512), `--out-tok` (128), `--warmup` (2), `--timeout` (600 s), `--slo-ttft` (2.0 s, p95), `--slo-tpot` (0.10 s/token, p95), `--hw` (free text), `--out` (`out/serving`). Output: `out/serving/profile_<label>.json`.

### (g) Closed-loop trace replay and dashboard

`replay.py` replays a window of a per-minute series (from step (a)) in real time: each trace minute it issues that minute's requests to the least-loaded ready replica, asks the policy how many replicas minute t+h needs, and starts or (after `--cooldown` minutes) drains and stops replicas. Policies: `reactive`, `lstm` (online q-quantile LSTM from `--model`), `hybrid` (max of both). The LSTM model comes from step (b) with `--save-model`.

Pick `--start-b` (a minute index `b` from the series). For example, to print the approximate test window of a dataset:

```bash
python -c "import glob,pandas as pd; s=pd.concat(pd.read_parquet(p) for p in glob.glob('out/local/series_res60/*.parquet')); s=s[s.dataset=='azure_code']; lo,hi=int(s.b.min()),int(s.b.max()); print('test window b from', lo+int(0.85*(hi-lo)), 'to', hi)"
```

**fake backend** (no GPUs; in-process FIFO replicas with capacity `--cap` and cold start `--fake-cold-s` seconds). `--minute-s` compresses time; scale `--fake-cold-s` with it (18 s = 3 trace minutes at `--minute-s 6`):

```bash
for pol in reactive lstm hybrid; do
  python src/serving/replay.py --policy $pol --dataset azure_code --start-b <b> --minutes 60 \
    --backend fake --cap 300000 --peak-replicas 3 --max-replicas 4 --minute-s 6 --fake-cold-s 18 \
    --model out/local/model_azure_code_lstm_q90_h3.pt --tag fake_$pol
done
```

**url backend** (always-on servers; "start" only adds a server to the routing set after `/health` answers):

```bash
python src/serving/replay.py --policy hybrid --dataset azure_code --start-b <b> --minutes 60 \
  --backend url --urls http://127.0.0.1:8080,http://127.0.0.1:8081 --cap <measured tok/min> --peak-replicas 2
```

**ec2 backend** (real cold starts: stopped GPU instances from `aws/gpu/gpu.sh clone`, vLLM starts at boot; uses boto3 with your AWS credentials):

```bash
python src/serving/replay.py --policy hybrid --dataset azure_code --start-b <b> --minutes 90 \
  --backend ec2 --instances <iid-1>,<iid-2>,<iid-3> --served-model qwen3.5-9b \
  --cap <capacity_tok_per_min_at_slo from loadgen> --peak-replicas 3 --price <USD per replica-hour> --stop-at-end
```

Options: `--policy` (required: `reactive|lstm|hybrid`), `--dataset` (`azure_code`), `--start-b` (required), `--minutes` (60), `--series` (`out/local`, directory containing `series_res60/`), `--model` (`out/local/model_azure_code_lstm_q90_h3.pt`), `--horizon` (3; reactive only, the LSTM carries its own), `--cap` (required, tokens/min per replica), `--peak-replicas` (3), `--scale` (overrides the peak-based scaling), `--headroom` (1.2), `--min-replicas` (1), `--max-replicas` (4; fake backend pool size), `--cooldown` (5 minutes), `--minute-s` (60 = real time), `--max-in` (3072), `--max-out` (512), `--timeout` (300 s), `--slo-ttft` (2.0 s), `--price` (0.0), `--backend` (`fake|url|ec2`, default `fake`), `--fake-cold-s` (180), `--urls`, `--instances`, `--region` (`ap-northeast-2`), `--port` (8000), `--served-model`, `--stop-at-end`, `--tag`, `--out` (`out/serving`).

Outputs: `out/serving/live_<tag>.json` (updated every trace minute) and `out/serving/replay_<tag>.json` (summary: TTFT p50/p95/p99, SLO attainment, replica-minutes, GPU cost, measured cold starts; plus per-minute, per-request and replica-event logs).

**Dashboard** (side-by-side view of two runs; reads `live_*.json` from one or more `--dir`; Chart.js is vendored in `src/serving/static/`, so it works offline):

```bash
python src/serving/dashboard.py --dir out/serving out/aws_gpu/replay --port 8050     # open http://127.0.0.1:8050
```

URL options: `?a=<tag>&b=<tag>` picks the left/right runs, `play=1` animates a finished run from minute 0, `speed=2` sets trace minutes per second, `full=1` adds the GPU-count chart. Space pauses playback.

**Presentation demo** (`src/serving/demo.py`):

```bash
python src/serving/demo.py            # plays back the recorded AWS L4 runs: reactive vs hybrid
python src/serving/demo.py --live     # runs both controllers now against simulated GPUs (3 s per trace minute, ~3 min)
```

The default mode replays the measured AWS runs (27 vs 1 late responses). `--live` runs the same controller code against fake replicas with a scaled 131 s cold start; it shows the controller acting in real time, but the simulated server is noisy, so its numbers are not measurements.

### (g2) Real-GPU replicas on a local server (`serving_box/`, `--backend proc`)

The measured serving results use a Linux workstation with 2× AMD Radeon AI PRO R9700 32 GB (gfx1201), Ryzen 9 9950X3D, ROCm, Qwen3.5-9B (BF16 for vLLM, Q4_K_M GGUF for llama.cpp). With `--backend proc`, each replica is a server process pinned to one GPU; starting a replica runs `--proc-cmd` and waits for `/health`, so every cold start is real.

```bash
# on the GPU server: copy src/ and serving_box/*.sh to ~/inferflow/ (series parquet in data/series_res60/, LSTM .pt in out/local/)
cp serving_box/*.sh ~/inferflow/ && cd ~/inferflow
bash coldstart_all.sh                   # cold-start suite: llama.cpp and vLLM, warm and dropped page cache
nohup bash replay_all.sh > logs/replay_all.log 2>&1 &   # reactive, hybrid, lstm; 60 min each
```

`serving_box/vllm_replica.sh <gpu> <port>` starts one vLLM container (ROCm image) on one GPU; `replay_all.sh` passes it as `--proc-cmd "bash vllm_replica.sh {gpu} {port}"` with `--proc-stop-cmd "docker rm -f inferflow-vllm-g{gpu}"`, `--gpus 0,1`, `--cap 193784` (vLLM capacity at SLO from `loadgen.py`) and `--peak-replicas 1.4`. Copy `out/serving/live_*.json` back and run the dashboard (step g) to watch or replay the runs.

### (h) AWS GPU replicas (`aws/gpu/gpu.sh`)

Creates EC2 GPU instances in `ap-northeast-2` tagged `project=inferflow-gpu`, from the latest "Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 24.04)", with a 120 GB gp3 root volume. On first use it creates the key pair `inferflow-gpu` (saved to `~/.ssh/inferflow-gpu.pem`) and a security group `inferflow-gpu` that opens ports 22, 8000 and 8080 to the caller's current public IP only. `setup_replica.sh` (user-data) installs vLLM, downloads `Qwen/Qwen3.5-9B` (served FP8-quantised at load as `qwen3.5-9b` on port 8000 by a systemd unit `vllm.service`), the Q4_K_M GGUF and a llama.cpp CUDA build (under `/opt/llama`); boot milestones go to `/var/log/inferflow-boot.log`. GPU instances are billed while running; an account G-instance vCPU quota is required.

```bash
bash aws/gpu/gpu.sh launch [g6.xlarge]          # builder instance; prints the instance id
bash aws/gpu/gpu.sh wait <iid>                  # until vLLM /health answers; prints the URL (use for loadgen, step f)
bash aws/gpu/gpu.sh bake <iid>                  # stop + create AMI "inferflow-qwen35-9b-<date>"; prints the AMI id
bash aws/gpu/gpu.sh clone <ami> 3 [g6.xlarge]   # 3 replicas, warmed once, left stopped; prints iid-1,iid-2,iid-3
bash aws/gpu/gpu.sh coldstart <iid> 3           # 3 stop/start cycles -> out/serving/coldstart_<iid>.tsv
bash aws/gpu/gpu.sh ssh <iid> [cmd]
bash aws/gpu/gpu.sh list
bash aws/gpu/gpu.sh stopall                     # stop all tagged instances
bash aws/gpu/gpu.sh terminateall                # terminate all tagged instances (AMI/snapshots are kept; deregister separately)
```

**Measured run (11 Dec 2026).** The account's on-demand G quota was still 0 at the time (8 vCPUs were approved later), but 16 vCPUs of G spot were approved, so the benchmark ran on one persistent-spot `g6.2xlarge` (NVIDIA L4 24 GB, 8 vCPU EPYC 7R13, vLLM 0.35, Qwen3.5-9B FP8), about one hour, roughly 0.60 USD:

```bash
export MSYS_NO_PATHCONV=1                                  # Git Bash on Windows: keep /dev/sda1 as is
SPOT=1 bash aws/gpu/gpu.sh launch g6.2xlarge               # ~5 min to healthy (setup 384 s incl. first compile)
# copy src/, aws/gpu/bench.sh and out/series_box/ (the R9700 run's series) to ~/repo, then on the instance:
sudo bash aws/gpu/bench.sh g6.2xlarge-L4-vllm-fp8         # profile, 3 process cold starts, LSTM GPU/CPU -> out/aws_gpu/
bash aws/gpu/gpu.sh coldstart <iid> 2                      # whole-VM stop/start cold start
bash aws/gpu/gpu.sh terminateall                           # and cancel the spot request
```

Results: capacity at the SLO 80,344 tok/min (C = 16; R9700 vLLM BF16: 193,784), 23.9 out tok/s and p95 TTFT 0.13 s at C = 1; vLLM process restart 53–66 s; whole VM 147 s from start to healthy (17.6 s to `running`, 52.7 s reading the weights from EBS into an empty page cache after the reboot), and the second start failed with `InsufficientInstanceCapacity` (no spot capacity). At 0.58 USD/h spot (1.20 on-demand) that is 0.12 USD (0.25) per million tokens at the SLO. LSTM training on the L4 with cuDNN: Azure code 1.4 s, BurstGPT 15.5 s (MAE 2,384), against 402 s on the instance's 8 vCPUs and 123 s on the Ryzen 9 9950X3D. Files: `out/aws_gpu/`, `out/serving/profile_g6.2xlarge-L4-vllm-fp8.json`, `out/serving/coldstart_i-091d3fdefd905bbfd.tsv`.

The comma-separated id list printed by `clone` is the `--instances` argument of `replay.py --backend ec2` (step g).

### (j) Research-gap experiments: choosing q, prefill/decode capacity, cloud replay

Three follow-ups on the limitations listed in the paper, run on 11–12 Dec 2026 on AWS L4 instances (one on-demand `g6.2xlarge` plus two persistent-spot ones; each boots with a 5-hour self-shutdown, `RUN_CAP_MIN` in `setup_replica.sh`).

**Quantile sweep and choosing q.** Trains the mean LSTM and quantile LSTMs for q = 0.5, 0.7, 0.8, 0.9, 0.95, 0.99 on the three traces, simulates predictive-q and hybrid policies for each, and checks a leakage-free way to pick q: the smallest q that meets an SLO target on the first half of the test set, evaluated on the second half.

```bash
sudo bash aws/gpu/gap_bench.sh sweep               # on the L4 (stops vLLM while training) -> out/quantile_sweep/
python src/experiments/quantile_sweep.py           # -> out/quantile_sweep/quantile_sweep.csv, quantile_selection.csv,
                                                   #    figures/quantile_sweep.png/.pdf
```

**Prefill/decode capacity model.** Measures the capacity at the SLO on a grid of prompt lengths {128, 512, 2048, 4096} × output lengths {16, 128, 512} and fits replica-seconds per request at the SLO as `t = c0 + a·in + b·out + d·in·out` (non-negative least squares on relative error), then compares the replicas it implies on each trace with the token-sum rule (one capacity measured at 512/128).

```bash
sudo bash aws/gpu/gap_bench.sh grid                # on the L4 -> out/aws_gpu/grid/profile_grid-in*-out*.json (~70 min)
python src/experiments/capacity_model.py           # -> out/aws_gpu/capacity_model.json, figures/capacity_model.png/.pdf
```

Results:

- Quantiles: from q = 0.9 up, forecast coverage is close to nominal (0.92–0.99) and each trace gives a monotone SLO/cost frontier. Azure code: q0.95 alone 99.61 % SLO at 0.8 % lower cost than reactive (97.45 %); q0.99 99.85 % for +5.3 %. BurstGPT flattens: q0.99 99.06 % for +47 % replica-hours. Picking q on the first half chose q0.9 on Azure code (99.85 % on the second half) but q0.5 on Azure conversation and BurstGPT (98.46 % and 95.42 % on the second half, against 98.92 % and 96.58 % for a fixed q0.9): under drift a fixed high quantile with the reactive floor is safer.
- Capacity: without the `in·out` term the fit is off by a median 34 %; with it 5 % (log-space R² 0.995; a = 0.26 ms/prompt token, b = 0.72 ms/output token, d = 4.6 µs). One L4 serves 24k (4096/512) to 199k (4096/16) tokens/min at the SLO. The token-sum rule over-provisions Azure code (2,549 in / 22 out) 2.06×, fits Azure conversation (1.00×) and gives BurstGPT 20 % too few replicas. Check outside the grid: at 2,549/22 the model predicts 167k tokens/min and the L4 measured 151,224 (10 % error; concurrency 2).

**Cloud closed-loop replay.** Three `g6.2xlarge` VMs (NVIDIA L4, vLLM FP8, Qwen3.5-9B): one on-demand (always the first replica) and two persistent-spot ones, all prepared with `gpu.sh` and left stopped. The window (Azure code test set, start `b = 28597661`, 60 minutes) was picked because its load ramps between one and three replicas; the capacity is the one measured at the window's request shape (2,549 in / 22 out). Each new replica is a real VM start (`--backend ec2`); a start refused because a just-stopped spot request is still `marked-for-stop` or capacity is short is retried every 15 s and counts as cold start.

```bash
python src/serving/loadgen.py --url http://<ip>:8000 --model qwen3.5-9b --label replay-shape-in2549-out22 \
  --conc 1 2 4 8 --duration 45 --in-tok 2549 --out-tok 22 --out out/aws_gpu      # 151,224 tok/min at C = 2
for P in reactive hybrid; do
  python src/serving/replay.py --policy $P --dataset azure_code --start-b 28597661 --minutes 60 --cap 151224 \
    --peak-replicas 2.0 --min-replicas 1 --max-replicas 3 --backend ec2 --region ap-northeast-2 --port 8000 \
    --instances <on-demand-iid>,<spot-iid-1>,<spot-iid-2> --served-model qwen3.5-9b --tag aws_l4_$P --out out/aws_gpu/replay
done   # reset between runs: first instance running, the others stopped and their spot requests settled
python src/serving/replay_table.py --dir out/aws_gpu/replay --prefix aws_l4_
python src/experiments/replay_timeline.py      # -> figures/replay_aws_l4.png/.pdf
```

- Cloud replay (4,536 requests each): reactive 99.40 % of requests ≤ 2 s (27 late, p95 1.34 s, max 3.9 s, 98.3 % of minutes within the SLO, 131 replica-min, 1.91 USD billed); hybrid 99.98 % (1 late, p95 1.22 s, max 2.0 s, 100 % of minutes, 134 replica-min, 1.96 USD). The hybrid asked for the second VM at minute 0 (serving at minute 2), reactive at minute 3 (serving at minute 5; p95 TTFT 3.1 s meanwhile). VM cold starts 131–136 s; restarting a VM stopped minutes earlier took 480 s (spot request still marked for stop) or did not finish within the remaining 9 minutes. 9 and 10 requests failed with `ServerDisconnectedError` (idle keep-alive connections closed by the server), excluded from the SLO share and the same in both runs.

### (i) Figures

`make_figures.py` writes PNGs to `figures/` and reads: `out/local/series_res60/` (split), `out/emr/acc/report_*` and `out/local/lstm_*_h3.json` (accuracy), `out/local/preds_burstgpt_lstm.csv` and `out/emr/acc/preds_burstgpt_gbt_log/` (forecast), `out/emr/w*/report_*` (scaling; also writes `out/emr_scaling_median.csv`), `out/emr/acc/simulation.json` (simulation), `out/emr/final/*/report_*` (bigscale; needs `sec_w1_r1`, `sec_w4_r1`, `req_w1_r1`, `req_w4_r1`).

```bash
python src/figures/make_figures.py all            # or any of: split accuracy forecast scaling simulation bigscale
pip install diagrams pillow                       # only for the architecture diagram
python src/figures/architecture.py figures/architecture.png
```

---

## 5. Key results

All numbers are from the paper (`paper/inferflow.pdf`); the source files are listed per row.

| Experiment | Metric | Value | Source file |
|---|---|---|---|
| Forecast accuracy, BurstGPT (h = 3 min) | test MAE, tokens/min | persistence 2,800; best = RF (log target) 2,365; LSTM 2,441; LSTM q0.9 4,857 | `out/emr/acc/`, `out/local/lstm_burstgpt_h3*.json` |
| Forecast accuracy, Azure code / conv | test MAE, 10³ tokens/min | code: persistence 553.4, RF 460.7, LSTM 466.0 · conv: persistence 259.4, LR (log) 236.6, LSTM 339.8 | `out/emr/acc/`, `out/local/lstm_azure_*` |
| Token vs. request features | GBT MAE reduction with token-aware features | −21.1 % / −1.4 % / −60.5 % (BurstGPT / Azure code / Azure conv) | `out/emr/acc/` |
| EMR per-minute scaling (1/2/4 workers) | ETL time, end-to-end time | ETL 147.5 → 81.4 → 44.7 s (3.30×); end-to-end ≈ 470–476 s (training-bound) | `out/emr_scaling_median.csv` |
| EMR scale-out (54.7M requests, 1/3/4/5/6 workers) | speedup S, efficiency E = S/p, cost | per-request S = 10.4 / 13.7 / 16.2 / 18.9 (E 3.46 → 3.16), 2.45 → 0.45 USD; per-second S = 2.11 / 2.64 / 2.94 / 3.09 (E 0.70 → 0.52), 0.40 → 0.45 USD | `out/emr/final/`, `out/emr/perf_table.md` |
| Spark UI evidence (per-request) | total executor time, GC share, disk spill | 1 worker: 57.2 ks, 25 % GC, 2.5 GB spill; 6 workers: 12.9 ks, 11 % GC, no spill | `out/emr/spark_metrics.csv`, `figures/evidence/` |
| EMR scale-out repeats (3 and 6 workers × 3) | end-to-end time mean ± s.d. | per-request 1,484 ± 58 / 823 ± 4 s; per-second 1,162 ± 57 / 820 ± 4 s (spread 4–5 % at 3 workers, 0.5 % at 6); runs r2/r3 used `REP=2/3`, spot workers except w3 r3 (on-demand) after repeated spot reclaims | `out/emr/final/*_r2`, `*_r3`, `out/emr/perf_table.md` |
| EMR per-minute repeats (1/2/4 workers × 3) | end-to-end time mean ± s.d. | 485 ± 16 / 472 ± 23 / 497 ± 47 s (training-bound) | `out/emr/perf_table.md` |
| Distributed LSTM (DDP) | training time, MAE at 1/2/4 processes | 63.8 / 53.2 / 39.3 s (1.62×); MAE 455.2k / 453.1k / 452.9k | `out/local/lstm_distributed_azure_code.json` |
| Policy simulation (h = 3) | SLO attainment, reactive → hybrid | BurstGPT 97.68 → 98.16 %; Azure code 97.45 → 99.61 %; Azure conv 98.53 → 99.46 %; +1.6–4.8 % replica-hours; hybrid ≥ reactive on 248/248 one-hour windows | `out/local/policies_*.json` |
| Serving Qwen3.5-9B | output tok/s at concurrency 1; capacity at SLO; cold start | laptop CPU 1.46 tok/s (cannot meet SLO); R9700 llama.cpp Q4_K_M 78.9 tok/s, 62,040 tok/min, 0.8 s; R9700 vLLM BF16 38.1 tok/s, 193,784 tok/min, 69 s (79 s with dropped page cache) | `out/serving/profile_*.json`, `out/serving/coldstart_*.tsv` |
| Closed-loop replay (Qwen3.5-9B, 2× R9700, vLLM) | TTFT p95, SLO attainment, replica-minutes | 3,927 requests, 60 min Azure-code replay: fixed 1 GPU 99.54% within SLO (p95 1.32 s, 60 replica-min); reactive 100% (p95 0.77 s, 101 rmin, 11 decision changes); LSTM q0.9 99.97% (p95 0.78 s, 98 rmin, 2nd GPU at min 22); hybrid 100% (p95 0.78 s, 101 rmin, 3 changes); real cold start 69–70 s | `out/serving/replay_*.json` |
| Serving on AWS GPU (g6.2xlarge, L4, vLLM FP8, spot) | capacity at SLO, cost per 1M tokens, cold start | 80,344 tok/min (41% of R9700 vLLM); 0.12 USD/M tokens spot, 0.25 on-demand; process restart 53–66 s, VM start 147 s, next VM start failed (no spot capacity) | `out/aws_gpu/`, `out/serving/profile_g6.2xlarge-L4-vllm-fp8.json` |
| Quantile sweep (q = 0.5–0.99, L4-trained) | SLO / cost vs reactive; leakage-free choice of q | monotone frontier; Azure code q0.95 99.61 % at −0.8 % cost; BurstGPT q0.99 99.06 % at +47 %; q picked on first half fails under drift (q0.5 → 95.42 % vs fixed q0.9 96.58 % on BurstGPT) | `out/quantile_sweep/`, `figures/quantile_sweep.png` |
| Prefill/decode capacity model (L4) | fit error; replicas vs token-sum rule | t = c0 + a·in + b·out + d·in·out, median error 5 % (34 % without in·out); capacity 24k–199k tok/min; token-sum rule over-provisions Azure code 2.06×, BurstGPT −20 %; off-grid check 167k predicted vs 151k measured | `out/aws_gpu/capacity_model.json`, `out/aws_gpu/grid/` |
| Cloud replay (3× AWS L4 VMs, Azure code hour) | requests ≤ 2 s, late requests, cost | reactive 99.40 % (27 late, 1.91 USD) → hybrid 99.98 % (1 late, 1.96 USD); VM cold start 131–136 s, restart after a recent stop 480 s | `out/aws_gpu/replay/`, `figures/replay_aws_l4.png` |
| LSTM training, CPU vs GPU (Ryzen 9 9950X3D vs 1× R9700, ROCm) | train time, test MAE/RMSE at h = 3 | BurstGPT: GPU 71.3 s vs CPU 123.2 s (1.7×), MAE 2,382 vs 2,387; Azure code: 5.1 s vs 5.9 s (1.16×), MAE 464k vs 473k; 16 threads no faster than 8; MIOpen LSTM kernels did not train (Azure MAE 3.7M), so `--no-cudnn` is needed on RDNA4; AWS L4 with cuDNN: BurstGPT 15.5 s (8× the Ryzen), MAE 2,384 | `out/lstm_hw/lstm_hw.csv`, `out/aws_gpu/lstm*/` |


---

## 6. Team and contributions

| Member | Student ID | Contributions |
|---|---|---|
| Pushkal Vashist | 202608447 | Spark pipeline (ETL, aggregation, features, MLlib) and EMR scale-out runs with Spark UI/cost analysis; mean and quantile LSTM, TorchDistributor DDP; simulator and hybrid policy; GPU serving, replay controller, AWS L4 experiments and capacity model; paper system, method and results |
| Lee Si Jie Joden | 202608439 | Literature on forecasting and baseline selection; feature and split design; EMR accuracy run and metric checks; spike-error analysis; drafts of the models and forecasting-results sections |
