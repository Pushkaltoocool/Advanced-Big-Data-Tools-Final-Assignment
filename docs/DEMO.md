# Live demo runbook (Windows laptop, PowerShell)

Each block is a part a team member can run and explain live (the course marks each student on running and
explaining the code they implemented). Times are measured on the presentation laptop (i7-1185G7, 8 threads).
Run everything from the repository root.

## 0. Once, before the talk

```powershell
$env:PYSPARK_PYTHON = (Get-Command python).Source          # Spark must find the real python.exe, not the Store alias
$env:PYSPARK_SUBMIT_ARGS = "--master local[8] --driver-memory 6g pyspark-shell"
# small demo input: both BurstGPT files + the first 2M requests of each Azure trace (346 MB, 9.3M requests)
New-Item -ItemType Directory -Force data/demo | Out-Null
Copy-Item data/raw/BurstGPT_1.csv, data/raw/BurstGPT_2.csv data/demo/
Get-Content data/raw/AzureLLMInferenceTrace_code_1week.csv -TotalCount 2000001 | Set-Content -Encoding utf8 data/demo/AzureLLMInferenceTrace_code_1week.csv
Get-Content data/raw/AzureLLMInferenceTrace_conv_1week.csv -TotalCount 2000001 | Set-Content -Encoding utf8 data/demo/AzureLLMInferenceTrace_conv_1week.csv
# start the dashboard in a second terminal and open http://127.0.0.1:8050
python src/serving/dashboard.py --dir out/serving --port 8050
```

## 1. Spark pipeline: ETL → per-minute buckets → features → MLlib (≈100 s)

```powershell
python src/inferflow_spark.py --input data/demo --output out/demo --horizon 3 --tag demo --models "lr+gbt" --gbt-iter 10
```

Show while it runs: the Spark UI at http://localhost:4040 (Jobs, Stages, SQL/DataFrame tabs). Afterwards:
`out/demo/report_demo.json` (row counts, stage timings, MAE/RMSE per model) and `out/demo/series_res60/`.
Code to walk through: `load_raw` (unified schema), bucketing with a generated zero-filled minute grid, the
window-function features, and the chronological 70/15/15 split in `src/inferflow_spark.py`.

## 2. LSTM forecast with the pinball loss (≈45 s at 2 epochs)

```powershell
python src/lstm_forecast.py --out out/demo --dataset burstgpt --lookback 30 --epochs 2 --quantile 0.9
```

Prints validation pinball loss per epoch, then MAE / RMSE / coverage (~0.94 for q0.9). Code: `Net`, the
pinball loss lambda, log1p target scaling, model selection on the validation split.

## 3. Distributed LSTM: Spark builds sequences, PyTorch DDP trains them (≈45 s)

```powershell
python src/lstm_distributed.py --series out/local/series_res60 --dataset azure_code --procs 1 2 --epochs 2 `
  --work out/demo/lstm_seq --out out/demo/lstm_distributed_demo.json
```

Code: `build_sequences` (Spark `lag`/`lead` window functions, train-only normalisation, Parquet shards) and
`train_fn` (each rank reads its own Parquet shards, `files[rank::world]`; DDP with gloo all-reduces the gradients). On Windows the ranks start with `mp.spawn`; on EMR with TorchDistributor.

## 4. Autoscaling policies in simulation (1 s)

```powershell
python src/simulate_policies.py --out out/local --dataset azure_code --horizon 3
```

Reproduces Table III: reactive 97.45 % vs hybrid 99.61 % of minutes within the SLO. Code: the fluid queue and
the five policies (`reactive`, `predictive mean`, `predictive q90`, `hybrid = max(reactive, q90)`, `oracle`).

## 5. Closed-loop controller, live (60 s, simulated replicas)

```powershell
python src/serving/replay.py --policy hybrid --start-b 28597646 --minutes 60 --series out/local --cap 193784 `
  --peak-replicas 1.4 --minute-s 1 --fake-cold-s 1.15 --backend fake --max-replicas 2 --tag demo_hybrid --out out/serving
```

The dashboard picks up `live_demo_hybrid.json` and draws it minute by minute. Then select the recorded real-GPU
runs (`r9700_vllm_reactive`, `r9700_vllm_hybrid`, ...) left and right to compare them. Code: `main_async`
in `src/serving/replay.py` (issue the minute's requests, ask the policy for t+h, start/drain replicas).

## 6. AWS evidence (no live cluster needed)

- `out/emr/perf_table.md`: T_p, throughput, S_p, E_p, cost and Spark UI metrics for every EMR run.
- `figures/evidence/`: real Spark UI pages of the 1- and 6-worker runs (spill on one worker).
- EMR console → cluster → "Spark history server" opens the persistent Spark UI of the finished clusters (kept 30 days).

## Fallback

If a live run fails, show its committed output instead: `out/local/report_*.json`, `out/local/lstm_*.json`,
`out/local/policies_*.json`, and the recorded replays in the dashboard.
