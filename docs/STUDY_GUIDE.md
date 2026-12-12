# InferFlow: Study Guide

Group 03, Pushkal Vashist (202608447) and Lee Si Jie Joden (202608439). Advanced Big Data Tools, Woosong University.
Final talk: Monday 14 December, 20 minutes plus questions.

This guide explains the whole project so you can present it and defend it. Every number comes from the paper
(`paper/inferflow.tex`), the README, or the result files in `out/`. Where sources disagree, the paper wins and the
disagreement is listed in Section 13.

---

## 1. The project in 60 seconds

**The problem.** Large language model (LLM) services run on GPUs. The work a GPU does is set by tokens (the pieces
of text in the prompt and the answer), not by the number of requests. And a new GPU server needs one to several
minutes to start, because it must load gigabytes of model weights. A normal "reactive" autoscaler adds a server
when it sees load rise, so it is always one start-up late, and users wait in the meantime.

**What we built.** InferFlow, a pipeline that:

1. turns 54.7 million public LLM requests (BurstGPT and the Azure LLM Inference 2024 traces) into per-minute
   token-load time series with Apache Spark, on a laptop and on AWS EMR;
2. trains forecasters on them: Spark MLlib linear regression, random forest and gradient-boosted trees, and a
   PyTorch LSTM, which can be trained data-parallel through Spark's TorchDistributor;
3. uses the forecasts to decide how many GPU replicas to run, first in a simulator, then in a closed-loop replay
   against real GPUs (two AMD R9700s and three AWS NVIDIA L4 VMs).

**The one finding to remember.** *Forecast accuracy and autoscaling quality are not the same thing.* The model
with the best average error (MAE) on BurstGPT made the **worst** autoscaler (93.9% SLO attainment against 97.7%
for plain reactive scaling), because forecasts that are right on average under-predict spikes. Our fix is to
forecast the **0.9 quantile** (deliberately high) and never scale below the reactive rule:
`hybrid = max(reactive, q0.9)`. That beat reactive scaling on all three traces (+0.47 to +2.16 percentage points
of SLO attainment for 1.6 to 4.8% more GPU time), and on real AWS GPUs it cut late responses from **27 to 1** for
2.6% more cost.

One-line version for the talk: **judge a forecast by the scaling decision it drives, not only by its MAE.**

---

## 2. Background concepts

### LLM serving
An LLM such as Qwen3.5-9B (the model we served) runs on a GPU inside a serving engine. A request arrives with a
prompt; the server returns generated text token by token. One running copy of the server on one GPU is a
**replica**. To serve more load you run more replicas.

### Tokens
A token is a word piece, roughly three quarters of a word. Requests differ hugely: in our replay window the average
request had 2,549 input tokens and 22 output tokens; other traces have shorter prompts and longer answers. That is
why we forecast **token load** (input plus output tokens per minute) instead of requests per minute. The ablation
backs this up: GBT with token-aware features has 21.1%, 1.4% and 60.5% lower MAE than request-only GBT on
BurstGPT, Azure code and Azure conversation.

### Prefill and decode
Serving has two phases. **Prefill** processes the whole prompt in parallel (fast per token). **Decode** produces
the answer one token at a time, each step attending over everything before it (slow per token, and slower with a
long prompt). This is why "capacity in tokens per minute" is not one fixed number (Section 7.10).

### TTFT and TPOT
- **TTFT, time to first token**: how long a user waits before the first word appears. This is the latency users feel.
- **TPOT, time per output token**: the gap between later tokens.

### SLO
A **service-level objective** is a latency target. Ours: p95 TTFT at most 2 s and p95 TPOT at most 0.1 s when
measuring capacity ("p95" = the value 95% of requests are below). In the simulator a minute "meets the SLO" if no
backlog is left at the end of it. In the replays we count requests with TTFT at most 2 s.

### Cold start
The time from "start a new replica" until it can answer requests. Measured: about 69 s for a vLLM process on the
R9700, 53 to 66 s for a vLLM process restart on the L4, and 131 to 136 s for a whole AWS VM starting from a settled
stopped state. Restarting a spot VM stopped only minutes earlier took 480 s, or did not finish within the
remaining 9 minutes.

### Autoscaling: reactive vs predictive
- **Reactive**: size the fleet from the load you see now (ours: `ceil(1.2 x load_now / capacity)`, 1.2 = 20%
  headroom). Simple, but always one cold start late on a rising edge.
- **Predictive**: size the fleet from a forecast of the load one cold start ahead (horizon h = 3 minutes in the
  main experiments, 6 as a check).
- **Hybrid (ours)**: take the larger of the two. Because the hybrid always has at least as many replicas as
  reactive in every minute, the queue under the hybrid can never be longer than under reactive (a short induction
  on the queue equation), so it can never miss a minute reactive meets. The forecast can only add capacity early.

### Quantile forecasting and the pinball loss
A model trained with squared error (MSE) predicts the **mean**; with absolute error, the **median**. Either way it
is below the true value about half the time, including most spikes. A capacity planner wants an **upper
quantile**: the value the load stays below 90% of the time (q0.9). You get it by training with the **pinball
loss** for tau = 0.9: errors where the forecast is too low are weighted 0.9, too high 0.1, so the model learns to
aim high. Its minimiser is exactly the conditional 0.9 quantile (Koenker and Bassett, 1978).
A useful fact we rely on: quantiles commute with any strictly increasing transform, so we can train in
log-and-standardised space and transform back, and still have the 0.9 quantile in tokens per minute.
**Coverage** = share of minutes where forecast >= actual. A good q0.9 forecaster covers about 90%; ours covered
93.2%, 91.4% and 94.6% on the three traces.

### Apache Spark
- **DataFrames**: tables distributed across machines, programmed with SQL-like operations (read CSV, group by,
  window functions, joins).
- **Catalyst**: Spark's optimiser. It turns DataFrame code into a physical plan of **RDD stages**. An RDD
  (resilient distributed dataset) is a partitioned, fault-tolerant collection; a stage is a set of tasks that run
  in parallel on partitions, separated by shuffles.
- **Executors**: worker JVM processes that run tasks. Our EMR setup: 2 executors per worker, 2 cores and 4.5 GB each.
- **Driver**: the coordinating process (on the primary node).
- **EMR (Elastic MapReduce)**: AWS's managed Hadoop/Spark cluster service. We used EMR 7.12 with Spark 3.5.6 on
  m5.xlarge nodes (4 vCPU, 16 GiB).
- **Spark History Server / Spark UI**: per-stage metrics (task time, garbage collection, spill). We used it to
  explain the superlinear speedup.

### MLlib models
Spark's machine-learning library, trained directly on DataFrames:
- **Linear regression (LR)**, L2 penalty 0.01.
- **Random forest (RF)**, 60 trees, depth 10, subsampling 0.8.
- **Gradient-boosted trees (GBT)**, 60 rounds, depth 6, step 0.1.
Each with the raw target and with a log1p target (log(1 + y), which tames huge spikes).

### LSTM
A long short-term memory network, a recurrent neural network for sequences. Ours: 2 layers, 64 hidden units,
dropout 0.1, a 64-32-1 output head, 53,825 parameters. Input: the last 30 minutes of log1p tokens, requests, input
tokens, output tokens and time of day, standardised with training-set statistics. Trained with AdamW, learning
rate 2e-3, 30 epochs, keeping the epoch with the best validation loss.

### DDP and TorchDistributor
- **DDP (DistributedDataParallel)**: PyTorch's data-parallel training. N processes each hold a copy of the model,
  each trains on its own slice of data, and gradients are averaged (all-reduce) every step, so all copies stay
  identical. We used the gloo backend (works on CPU).
- **TorchDistributor**: Spark's launcher for PyTorch training. It starts the N PyTorch processes (under Spark
  barrier mode on a cluster). In our design Spark builds the training sequences and writes Parquet shards; each
  rank reads its own shards. Spark and PyTorch meet at a Parquet boundary.

### vLLM
An open-source LLM serving engine with paged KV-cache management and continuous batching; it gives high
throughput per GPU. It exposes an OpenAI-compatible HTTP API (`/v1/completions`) and a `/health` endpoint. We also
measured llama.cpp (a lighter engine) for comparison.

### Spot vs on-demand
- **On-demand**: pay the list price; AWS will not take the machine away.
- **Spot**: spare capacity at a large discount (L4 g6.2xlarge: 0.58 USD/h spot vs 1.20 on-demand), but AWS can
  reclaim it, and a start can fail if no spare capacity exists. We hit that: one spot VM start failed with
  `InsufficientInstanceCapacity`.

---

## 3. Research gap and research questions

**Gap (paper, Introduction).** Published LLM autoscalers either react to observed token load (Ahmadpanah et al.)
or forecast inside a proprietary platform (SageServe). We found no public study that:

1. compares distributed big-data learners (Spark MLlib) with a deep sequence model on public LLM token traces
   under a leakage-free split;
2. examines what the forecast's **loss function** does to the autoscaling outcome;
3. reports what it costs to run such a pipeline at scale.

**Contributions (C1 to C4).**
- C1: a reproducible Spark pipeline on EMR (54.7M requests to per-minute and per-second series and per-request
  rows; MLlib on DataFrames; LSTM data-parallel through TorchDistributor).
- C2: evidence that mean-optimal forecasts under-predict spikes and can make a predictive autoscaler worse than a
  reactive one.
- C3: capacity-oriented forecasting: a q0.9 pinball-loss LSTM plus the hybrid policy, better on all three traces.
- C4: a strong-scaling study on 1 to 6 EMR workers and a closed-loop replay method against real GPUs.

Phrase the research questions like this if asked:
- RQ1: Which forecaster is most accurate on public LLM token traces, and does token-awareness matter?
- RQ2: Does the most accurate forecaster give the best autoscaler?
- RQ3: Can a quantile forecast plus a reactive floor beat reactive scaling, and at what cost?
- RQ4: How does the Spark pipeline scale on EMR, and what does it cost?
- RQ5: Does the mechanism hold with real GPUs and real cold starts?

---

## 4. Data

### The traces (paper Table I)

| Trace | Series name | Requests | Span |
|---|---|---|---|
| BurstGPT v2, files 1 and 2 | burstgpt | 5,288,173 | 121 days |
| BurstGPT v2, file 3 | burstgpt_late | 5,344,021 | days 225 to 335 |
| Azure LLM 2024, code | azure_code | 16,803,695 | 1 week |
| Azure LLM 2024, conversation | azure_conv | 27,303,999 | 1 week |
| **Total** | | **54,739,888** | |

- BurstGPT has relative timestamps and logs failed requests with zero response tokens (99,666 in files 1 and 2).
  Azure has absolute timestamps.
- The per-minute experiments leave out BurstGPT file 3 (it follows a 104-day gap): 49,395,867 requests, about
  2.0 GB of CSV, 194,400 per-minute buckets. The scale-out runs include file 3 as a separate series.
- BurstGPT's test window is a **regime shift**: mean load 3.0k tokens/min, against 14.9k in training. Keep this in
  mind when BurstGPT numbers look odd.

### Schema unification
Both families are read from CSV into one schema: dataset, timestamp, input tokens, output tokens, model, failed.
Row counts are checked against the raw files, so nothing is silently dropped.

### 60-second buckets and zero-fill
Requests are grouped into 60 s buckets per dataset. Empty minutes would simply be missing after a group-by, so we
generate the full minute grid and left-join, filling gaps with zero. Why it matters: a "lag 5" feature must mean
"5 minutes ago", not "5 rows ago"; without zero-fill, quiet periods would silently shift every lag.

### Features (41 token-aware, 16 request-only)
- Lags 1, 2, 3, 4, 5, 10, 15, 30, 60 of tokens and of requests.
- Rolling mean, standard deviation and maximum of tokens over 5, 15 and 60 minutes.
- Time of day as sine and cosine, day of week.
- The load one day earlier (lag 1440 minutes).
Total 41 token-aware features; a 16-feature request-only set exists for the ablation.

### Chronological 70/15/15 split, and why
Per dataset, strictly by time: first 70% of minutes train, next 15% validation, last 15% test. All window features
look backwards only. **Leakage** means information from the future reaching training; a random split would let the
model see minutes right next to test minutes and overstate accuracy. A strict time split mimics real deployment:
you only ever know the past. The Azure test sets are 1,296 minutes each.

---

## 5. Pipeline and architecture walk-through

Use `figures/architecture_full.png`. It has three zones: AWS (region ap-northeast-2, Seoul), the operator laptop,
and the on-prem GPU server. The numbered flows:

1. **Download and upload.** The public traces (BurstGPT from GitHub, Azure from the Azure public dataset) are
   downloaded and copied unchanged into Amazon S3 (`raw/`).
2. **EMR reads raw.** An EMR 7.12 cluster (one m5.xlarge primary, 1 to 6 m5.xlarge core workers, spot or
   on-demand) runs the PySpark script as EMR steps: unify schema, 60 s buckets with zero-fill, 41 features,
   chronological split, MLlib models with baselines. Clusters are launched from the laptop with
   `aws/emr_benchmark.sh` and related scripts.
3. **EMR writes curated outputs** to S3 `out/`: Parquet series and features, metrics, predictions.
4. **Observability.** Executor metrics go to CloudWatch; event logs go to the persistent Spark History Server,
   which we used for the per-stage GC, spill and executor-time analysis.
5. **`aws s3 sync`** brings `out/` (the per-minute series) down to the laptop.
6. **Controller to EC2.** On the laptop, `replay.py` runs the policy each trace minute and starts or stops GPU VMs
   through the EC2 API, and replays that minute's trace requests to ready replicas, measuring TTFT.
7. **Capacity sweep.** `loadgen.py` measures each engine's capacity at the SLO by sweeping concurrency; that
   number is the controller's per-replica capacity.
8. **On-prem backend.** The same controller drives the local R9700 server through the "proc" backend: it starts and
   stops one vLLM Docker container per GPU (`serving_box/vllm_replica.sh`) and sends the same requests.
9. **Dashboard.** The controller writes `live_*.json` and `replay_*.json`; the FastAPI dashboard (`dashboard.py`,
   launched by `demo.py`) shows them live or as playback.

On EC2: a golden AMI (`inferflow-qwen35-9b`, vLLM plus weights) is baked once with `aws/gpu/gpu.sh` and cloned into
three g6.2xlarge replicas (one on-demand, two persistent spot), inside a security group that opens ports 22, 8000
and 8080 to the operator's IP only. The laptop side also runs Spark `local[8]` (the same script), the LSTM
training (with DDP), and the autoscaling simulator.

---

## 6. Models and baselines, training details

| Model | Details | Role |
|---|---|---|
| Persistence | forecast = load now | what reactive scaling implicitly assumes |
| Seasonal naive | forecast = load 1440 minutes (one day) earlier | daily-pattern baseline |
| MLlib LR | L2, lambda 0.01; raw and log1p target | distributed linear model |
| MLlib RF | 60 trees, depth 10, subsample 0.8; raw and log1p | distributed tree ensemble |
| MLlib GBT | 60 rounds, depth 6, step 0.1; raw and log1p; plus a request-only GBT | boosting; ablation |
| LSTM (MSE) | 2x64, dropout 0.1, head 64-32-1, 53,825 params, 30-min look-back | deep sequence model, mean forecast |
| LSTM q0.9 | same network, pinball loss tau = 0.9 | capacity-oriented forecast |

- MLlib results in the paper come from the 4-worker EMR run; LSTM results from the laptop.
- LSTM target: standardised log(1 + y at t+h). AdamW, lr 2e-3, 30 epochs, best validation epoch kept.
- Policies (capacity c per replica, headroom 1.2): reactive `ceil(1.2 y_t / c)`; mean `ceil(1.2 yhat / c)`;
  q0.9 `ceil(qhat / c)` (no extra headroom, the quantile carries the margin); hybrid = max(reactive, q0.9);
  oracle `ceil(y_{t+h} / c)` (knows the future; a lower bound on cost).
- Simulator: a **fluid queue**. Demand above capacity carries over as backlog,
  `B_t = max(0, B_{t-1} + y_t - r_t c)`; a minute meets the SLO if `B_t = 0`. Each trace is scaled so its
  test-window peak needs 12 replicas. Replica-hours = sum of r_t / 60.

---

## 7. Results, section by section

### 7.1 Forecast accuracy (paper Table II)
Test MAE / RMSE at h = 3 minutes. BurstGPT in tokens/min; Azure in thousands of tokens/min.

| Model | BurstGPT | Azure code | Azure conv. |
|---|---|---|---|
| Persistence | 2,800 / 11,595 | 553.4 / 782.9 | 259.4 / 329.0 |
| Seasonal naive | 4,155 / 13,569 | 723.8 / 1,018.0 | 1,698.3 / 1,973.4 |
| LR | 3,331 / 10,994 | 465.5 / 649.4 | 280.0 / 351.4 |
| RF | 3,434 / 11,260 | **460.7** / 648.6 | 489.7 / 599.4 |
| GBT | 3,420 / 11,726 | 591.1 / 837.7 | 616.2 / 729.7 |
| GBT, request-only | 4,333 / 13,646 | 599.5 / 844.7 | 1,559.9 / 1,926.0 |
| LR, log target | 2,955 / 14,839 | 598.4 / 855.4 | **236.6** / 298.7 |
| RF, log target | **2,365** / 9,674 | 468.6 / 659.8 | 470.4 / 579.5 |
| GBT, log target | 2,559 / 14,665 | 550.6 / 781.3 | 420.0 / 524.8 |
| LSTM (MSE) | 2,441 / 10,261 | 466.0 / 647.9 | 339.8 / 413.2 |
| LSTM q0.9 (pinball) | 4,857 / 13,798 | 888.0 / 1,161.3 | 553.8 / 635.3 |

How to read it:
- **No single model wins.** BurstGPT: log-target RF best (2,365 vs 2,800 persistence), LSTM second (2,441).
  Azure code: RF, LR and LSTM within 1.2% of each other, about 16% below persistence. Azure conversation: only
  log-target LR beats persistence; tree models extrapolate poorly to that test window.
- MAE = average absolute error; RMSE punishes large errors more, so it reacts to spikes.
- The q0.9 LSTM has the **worst** MAE on purpose: it aims high. Do not apologise for this; it is the point.

### 7.2 Mean forecasts under-predict spikes (Fig. 1, `forecast_q90`)
Fig. 1 shows the Azure code test window: actual load, LSTM mean forecast, LSTM q0.9 forecast; the shaded hour is
the window later replayed on real GPUs.
- Mean LSTM: coverage only 49.2%, and it under-predicts **70.3%** of spike minutes (spike = test minute at or above
  the 95th percentile of training load).
- BurstGPT is worse: every MLlib model under-predicts at least 94.7% of spike minutes.
- q0.9 LSTM: coverage 93.2%, 91.4%, 94.6% (BurstGPT, Azure code, Azure conv.), and on Azure code it under-predicts
  only **15.2%** of spike minutes instead of 70.3%.

### 7.3 Best MAE gave the worst SLO
BurstGPT simulation with 20k tokens/min per replica: reactive meets the SLO in **97.7%** of minutes; predictive
scaling on mean forecasts reaches only 95.6% (LSTM), 95.5% (log GBT), 96.0% (log LR) and **93.9% (log RF)**. The
log RF has the best MAE and the worst SLO. Why: under-provisioning is asymmetric. One short minute builds a queue
that takes several minutes to drain; a little extra capacity is cheap. MAE treats over and under errors the same.

### 7.4 Quantile + hybrid (paper Table III)
SLO attainment (%) / replica-hours over the test window, h = 3 (last column h = 6):

| Policy | BurstGPT | Az. code | Az. conv. | Az. code, h=6 |
|---|---|---|---|---|
| Reactive | 97.68 / 468.9 | 97.45 / 131.9 | 98.53 / 219.7 | 95.98 / 131.8 |
| LSTM mean | 95.83 / 454.0 | 98.92 / 132.9 | 99.85 / 231.9 | 98.61 / 131.8 |
| LSTM q0.9 | 98.07 / 488.3 | 98.53 / 127.1 | 97.76 / 213.5 | 97.53 / 126.8 |
| Hybrid | **98.16** / 491.6 | **99.61** / 134.1 | 99.46 / 225.5 | **98.76** / 134.0 |
| Oracle | 100.00 / 460.0 | 100.00 / 112.5 | 100.00 / 184.8 | 100.00 / 112.5 |

- Hybrid vs reactive: **+0.47 pp** (BurstGPT), **+2.16 pp** (Azure code), **+0.93 pp** (Azure conv.), for
  **4.8%, 1.6%, 2.6%** more replica-hours.
- 99th-percentile queueing delay: 92.3 s to 67.7 s on BurstGPT, 3.4 s to 0 on Azure code.
- The mean policy is best on Azure conv. (99.85%) but worst on BurstGPT (95.83%, below reactive). q0.9 alone is
  cheaper than reactive on both Azure traces but below it on Azure conversation. **Only the hybrid is never below
  reactive**, as the monotonicity argument guarantees.
- The oracle shows remaining headroom: 100% with 112.5 instead of 134.1 replica-hours on Azure code.

### 7.5 248 one-hour windows and the horizon check
- Over **248** one-hour windows of the Azure code test set, the hybrid was never worse than reactive in any window,
  and better by **1.06 pp** on average.
- At h = 6 minutes on Azure code, reactive drops to 96.0% while the hybrid reaches 98.8% (**+2.78 pp**) for 1.7%
  more replica-hours. The longer the cold start, the more forecasting is worth.

### 7.6 Quantile sweep and choosing q (Fig. 2, `quantile_sweep`)
Fig. 2 plots SLO attainment against cost relative to reactive for q = 0.5 to 0.99, alone ("predictive q") and
floored by reactive ("hybrid"), on the three traces (models retrained on an AWS L4; the hybrid at q = 0.9 is within
0.13 pp of Table III).
- From q = 0.9 up, coverage is close to nominal (0.92 to 0.99), and each trace gives a **monotone SLO/cost
  frontier**: higher q, higher SLO, higher cost.
- Azure code: q0.95 alone reaches 99.61% at 0.8% **lower** cost than reactive; q0.99 reaches 99.85% for 5.3% more.
- BurstGPT flattens: q0.99 buys 99.06% for 47% more replica-hours.
- So the quantile is the knob that **prices the SLO**. In newsvendor terms the optimum is q = c_u / (c_u + c_o),
  where c_u is the cost of a late minute and c_o the cost of an idle replica-minute.
- **Choosing q from data is fragile.** Picking the smallest q that meets 99% on the first half of each test set
  chose q0.9 on Azure code (99.85% on the second half) but q0.5 on Azure conversation and BurstGPT, whose first
  halves are easier; on the second halves those reach 98.46% and 95.42%, against 98.92% and 96.58% for a fixed
  q0.9. Under drifting load, **a fixed high quantile floored by reactive is safer.**

### 7.7 EMR scaling and the Spark UI explanation (paper Table IV, `emr_scaling`, `emr_resources`)
**Per-minute task** (49.4M requests, three repeats, medians): ETL time 147.5 s on 1 worker, 81.4 s on 2, 44.7 s on
4 (3.30x, 1.11M rows/s), but end-to-end time stays about 470 to 476 s (E4 = 0.24). After aggregation there are only
190,080 feature rows, too small to benefit from more executors. Honest point: the per-minute task is too small to
need a cluster.

So we added two tasks over all **54.7M** requests:
- **Per-request**: predict each request's output tokens at arrival (about 38.0M training rows).
- **Per-second**: a per-second series labelled with the tokens in the 60 s ending three minutes ahead (21.2M buckets).

| Task | p | T (s) | rows/s | S | E | USD | Work (ks) | GC / spill |
|---|---|---|---|---|---|---|---|---|
| Per-request | 1 | 15,510 | 3.5k | 1.00 | 1.00 | 2.45 | 57.2 | 25% / 2.5 GB |
| | 3 | 1,496 | 36.6k | 10.37 | 3.46 | 0.47 | 13.3 | 15% / 2.5 GB |
| | 4 | 1,129 | 48.5k | 13.73 | 3.43 | 0.45 | 13.4 | 12% / 0.2 GB |
| | 5 | 960 | 57.0k | 16.15 | 3.23 | 0.46 | 13.2 | 11% / 0 |
| | 6 | 819 | 66.9k | 18.95 | 3.16 | 0.45 | 12.9 | 11% / 0 |
| Per-second | 1 | 2,537 | 21.6k | 1.00 | 1.00 | 0.40 | 3.3 | 10% / 0 |
| | 3 | 1,203 | 45.5k | 2.11 | 0.70 | 0.38 | 3.4 | 4% / 0 |
| | 4 | 960 | 57.0k | 2.64 | 0.66 | 0.38 | 3.3 | 4% / 0 |
| | 5 | 863 | 63.4k | 2.94 | 0.59 | 0.41 | 3.3 | 3% / 0 |
| | 6 | 821 | 66.7k | 3.09 | 0.52 | 0.45 | 3.4 | 3% / 0 |

Definitions: speedup S_p = T_1 / T_p; efficiency E_p = S_p / p; work = total executor time.

- **ETL throughput is near-linear**: 0.32 to 0.35M rows/s on one worker to 1.53M on six.
- **Per-second: S6 = 3.09, E6 = 0.52.** Total executor time is constant (3.3 to 3.4k s), so the lost efficiency
  is serial driver-side work (Amdahl's law), not wasted executor work.
- **Per-request: S6 = 18.95, superlinear (E > 1).** Why: the one-worker run does **4.3x more work** (57.2k vs
  12.9 to 13.4k executor-seconds). 25% of its task time is JVM garbage collection (11 to 15% otherwise), it spills
  2.5 GB to disk and needs 3.7x the CPU time. This is consistent with cached partitions of the 38M training rows
  being evicted from two 4.5 GB executors and recomputed in GBT's repeated passes. The three-worker run spills as
  much but does normal work, so spill alone does not explain it. **The baseline is unfairly slow; the
  superlinearity is a memory effect, not magic.** Say this before an examiner does.
- **Bigger was cheaper**: per-request run 2.45 USD on one worker vs 0.45 USD on six (on-demand 0.284 USD per
  node-hour including EMR fee).
- **Repeats**: three runs each at 3 and 6 workers: 1,484 +- 58 and 823 +- 4 s (per-request), 1,162 +- 57 and
  820 +- 4 s (per-second). Spread 4 to 5% at three workers, 0.5% at six, small against the speedups.

### 7.8 Distributed LSTM training (`ddp_scaling`)
With 1, 2 and 4 DDP processes on the laptop (Azure code, after 37.2 s of Spark sequence preparation): training
63.8, 53.2 and 39.3 s (**1.62x**), test MAE 455.2k, 453.1k, 452.9k: accuracy preserved. Sub-linear because the
model is small (53,825 parameters) and all ranks share one 8-thread CPU.

CPU vs GPU training: on one R9700 the BurstGPT LSTM trains 1.7x faster than on a Ryzen 9 9950X3D (71 vs 123 s;
MAE 2,382 vs 2,387); the small Azure code set gains only 1.16x. With AMD's MIOpen LSTM kernels the GPU model did not
train (Azure MAE 3.7M), so only PyTorch's native kernels kept accuracy. On an AWS L4 with cuDNN, BurstGPT trains in
15.5 s (MAE 2,384), 8x faster than the Ryzen and 4.6x faster than the R9700.

### 7.9 Hardware and serving (paper Table V)

| Hardware | Engine | Out tok/s | TTFT (s) | Capacity at SLO (tok/min) | Cold (s) |
|---|---|---|---|---|---|
| i7-1185G7 CPU (laptop) | llama.cpp | 1.46 | 24.2 | 0 | n/a |
| Iris Xe iGPU (laptop) | llama.cpp (Vulkan) | 1.63 | 14.2 | 0 | n/a |
| R9700 32 GB | llama.cpp | 78.9 | 0.19 | 62,040 | 0.8 |
| R9700 32 GB | vLLM (BF16) | 38.1 | 0.11 | 193,784 | 69 |
| AWS L4 24 GB | vLLM (FP8) | 23.9 | 0.13 | 80,344 | 53 to 66 |

- The laptop **cannot meet the SLO at any concurrency**, which is why real GPUs were needed.
- An L4 reaches 41% of the R9700's vLLM capacity (so the R9700 is 2.4x an L4), at 0.12 USD per million tokens on
  spot (0.25 on-demand).
- Note: "out tok/s" is at concurrency 1, where llama.cpp looks faster; vLLM wins at the SLO because it batches many
  requests.

### 7.10 Capacity model: prefill and decode (`capacity_model`)
Measured the L4's capacity at the SLO on a grid of 4 prompt lengths (128 to 4,096) x 3 output lengths (16 to 512)
and fit replica-seconds per request as `t = c0 + a*n_in + b*n_out + d*n_in*n_out` (non-negative least squares on
relative error).
- The interaction term (decode steps attending over a long prompt) is required: median error 34% without it,
  **5%** with it (R^2 = 0.995 in log space). a = 0.26 ms per prompt token, b = 0.72 ms per output token,
  d = 4.6 microseconds.
- One L4's capacity ranges from 24k tokens/min (4,096 in / 512 out) to 199k (4,096 / 16).
- At the traces' mean request shapes, a capacity measured at 512/128 **over-provisions Azure code (2,549 in / 22
  out) by 2.06x**, fits Azure conversation (1.00x), and gives BurstGPT **20% too few** replicas.
- Out-of-grid check: at 2,549/22 the model predicted 167k tokens/min and the L4 measured 151k (10% error). The
  measured 151k drives the cloud replay.

### 7.11 Closed-loop replays (paper Table VI, `replay_aws_l4`, dashboard)
The controller replays 60 minutes of the Azure code test window in real time. Each minute it sends that minute's
requests (scaled to the measured capacity) to the least-loaded ready replica, asks the policy for the replica count
three minutes ahead, starts replicas, or after five minutes of lower demand drains and stops them.

| Policy | p95 TTFT (s) | max (s) | SLO (%) | Replica-min | 2nd asked | Changes |
|---|---|---|---|---|---|---|
| *2x R9700, vLLM BF16 (local), 3,927 requests* | | | | | | |
| Fixed, 1 replica | 1.32 | 2.4 | 99.54 | 60 | n/a | n/a |
| Reactive | 0.77 | 1.7 | 100.00 | 101 | 19 | 11 |
| LSTM q0.9 | 0.78 | 2.1 | 99.97 | 98 | 22 | 3 |
| Hybrid | 0.78 | 1.6 | 100.00 | 101 | 19 | 3 |
| *3x AWS L4, vLLM FP8 (cloud), 4,536 requests* | | | | | | |
| Reactive | 1.34 | 3.9 | 99.40 | 131 | 3 | 6 |
| Hybrid | 1.22 | 2.0 | **99.98** | 134 | 0 | 5 |

- **R9700**: every policy kept all or all but one request within the SLO; even a single fixed replica got 99.54%,
  because the capacity measured with 512/128 prompts was conservative for the replayed requests (2,583 in, 23 out on
  average). That is what motivated the capacity model. Mechanism still visible: q0.9 asked for the second replica
  three minutes after reactive and used the fewest replica-minutes; the hybrid scaled as early as reactive with
  **3 instead of 11** decision changes (less flapping).
- **AWS L4** (the headline): the hybrid's forecast asked for the second VM at **minute 0** and it served from minute
  2; reactive asked at **minute 3**, and before its VM served at **minute 5** the p95 TTFT reached **3.1 s**. Over
  the hour: **27 vs 1** requests over 2 s (99.40% vs 99.98%; minutes within the SLO 98.3% vs 100%), for 2.3% more
  replica-minutes (**1.91 vs 1.96 USD** billed, +2.6%).
- 9 and 10 requests failed in the two runs when the server closed idle keep-alive connections; they are excluded
  from the SLO share and occurred equally in both runs.
- Cloud cold starts were 131 to 136 s from a settled stopped VM, but restarting a VM stopped a few minutes earlier
  was refused for 6 minutes (spot request still "marked for stop"), so that replica took 480 s, and the on-demand
  VM that reactive scaling had stopped was not back within the remaining 9 minutes. Lesson: **scale-in should
  prefer replicas that can return quickly.**

---

## 8. Hurdles and how they were solved

| Hurdle | What happened | What we did |
|---|---|---|
| Campus GPU server | The university server's usage policy did not allow this kind of workload. | We did not work around the policy. GPU work moved to a separate R9700 server we had permission to use, and to AWS. |
| The laptop cannot serve | 1.46 to 1.63 output tok/s, capacity 0 at the SLO. | Measured it anyway (it is a result: Table V), then served on R9700s and L4s. |
| AWS GPU quota | On-demand G-instance quota was 0 at first; 16 vCPUs of G spot were approved. | Ran the first benchmark on a persistent-spot g6.2xlarge; on-demand quota (8 vCPUs) was approved later, so the replay used one on-demand plus two spot VMs. |
| Spot capacity | A second spot VM start failed with InsufficientInstanceCapacity. Restarting a just-stopped spot VM was refused while its request was "marked for stop". | Added a retry every 15 s on these errors in `replay.py` and counted the wait as cold start (that is the real cost). Turned it into a finding: prefer fast-returning replicas at scale-in. |
| Windows and torchrun | `torchrun` is not supported on Windows PyTorch. | On the laptop the DDP ranks start with `mp.spawn`; on Linux/EMR with TorchDistributor. Same training function. |
| MIOpen LSTM kernels | AMD's vendor LSTM kernels did not train (Azure MAE 3.7M). | Used PyTorch's native kernels on the R9700; cuDNN on the L4 works. |
| SSO expiry | AWS IAM Identity Center tokens expired during long sessions. | Re-login with device-code flow (`aws sso login --use-device-code`), approvable from a phone. |
| Live demo noise | The simulated "live" mode on the laptop was noisy (one test: 106 vs 72 late requests, and the hybrid's story flipped). | The main demo plays back the **recorded real AWS run**; `--live` stays optional and is described as "the controller running", not a measurement. |
| Off-by-one in the dashboard | The dashboard's late count showed 25 instead of 27. | The dashboard now computes per-minute late counts from the full request log of finished runs. |
| Choosing q on drifting data | q picked on the first half of each test set failed on the second half. | Reported it honestly and recommended a fixed high q with the reactive floor. |
| Page limit | Adding the contributions section pushed the paper to 7 pages. | Trimmed text and resized a figure to return to 6 pages. |
| Per-minute task too small for a cluster | End-to-end time did not improve with workers. | Added the per-request (38M rows) and per-second (21.2M buckets) tasks over all 54.7M requests. |

---

## 9. Limitations and threats to validity (with honest answers)

1. **Most SLO results come from simulation.** The fluid queue assumes fixed capacity per replica and a cold start
   equal to the horizon. *Answer:* the simulator's main guarantee (hybrid never below reactive) is a mathematical
   property, and the real-GPU replays reproduce the mechanism; but the percentages are simulation numbers.
2. **The replays are one hour per policy per platform.** *Answer:* they show the mechanism on real hardware with
   real cold starts, not statistical significance. The statistics come from the 248-window analysis in simulation.
3. **The capacity model is not inside the autoscaler yet**, and was fitted on one GPU type and engine. *Answer:*
   it is future work; we did use it to pick the measured capacity for the cloud replay.
4. **Short Azure test sets** (1,296 minutes each) and **BurstGPT's regime shift** (test load 3.0k vs 14.9k tokens/min
   in training). *Answer:* the regime shift is why BurstGPT numbers behave differently; it is also a realistic test
   of drift.
5. **Superlinear speedup.** The one-worker baseline is memory-starved. *Answer:* we measured why (GC, spill, CPU time
   from the Spark history server). We do not claim Spark is magically superlinear.
6. **Spot vs on-demand workers** in the scale-out runs: same hardware, different price; times are comparable, costs
   are computed at on-demand prices.
7. **The hybrid costs more** (1.6 to 4.8% replica-hours). *Answer:* that is the price of the SLO, and the quantile is
   the knob to tune it.
8. **One model (Qwen3.5-9B), one region.** Results on other models and larger fleets are future work.
9. **The keep-alive failures** (9 and 10 requests) were excluded; they were equal in both runs and unrelated to the
   policy.

---

## 10. Likely examiner questions with model answers

1. **What is the main contribution in one sentence?**
   Mean-accurate forecasts make poor autoscalers because they under-predict spikes; a 0.9-quantile forecast floored
   by the reactive rule fixes that, in simulation on three traces and on real AWS GPUs.

2. **Isn't the hybrid just over-provisioning?**
   It adds capacity only when the forecast says load is coming, and only 1.6 to 4.8% replica-hours over reactive,
   far less than a static margin would need for the same SLO. The oracle (perfect foresight) shows the remaining
   gap. On Azure code, q0.95 alone even beat reactive's SLO at 0.8% lower cost. The quantile makes the trade-off an
   explicit, tunable price.

3. **Why not just increase reactive headroom?**
   Headroom scales the current load; it cannot see a spike that has not started yet. The problem is timing (one
   cold start late), not size. The h = 6 result shows the gap grows as cold starts get longer.

4. **Why not Kubernetes HPA or KEDA?**
   Those are reactive autoscalers driven by current metrics; they have the same one-cold-start-late problem. Our
   policy could be plugged into them as a custom metric. Our question is what signal to scale on, not the
   orchestration layer.

5. **Why use Spark for 54.7M rows? Pandas could do it.**
   54.7M rows (about 2 GB for the per-minute part) is at the edge of a laptop; the per-request task has 38M training
   rows and GBT makes repeated passes. We showed the one-worker run spends 25% of its time in GC and spills 2.5 GB:
   it is memory-bound, and six workers cut it from 15,510 to 819 s and from 2.45 to 0.45 USD. Also the same script
   runs on a laptop and on EMR, so the pipeline scales to real production logs, which are far bigger. And this is a
   big-data tools course: the point is to show the distributed path end to end.

6. **Why the LSTM if the random forest has a lower MAE on BurstGPT?**
   Exactly our finding: the best-MAE model gave the worst SLO. We need a model that can be trained with the pinball
   loss to forecast a quantile; the LSTM does that directly and is competitive on accuracy (second on BurstGPT,
   within 1.2% on Azure code). MLlib's RF and GBT do not offer a pinball loss.

7. **Why q = 0.9?**
   It is a standard upper quantile with coverage close to nominal; the sweep shows a monotone SLO/cost frontier, so q
   is a price knob (newsvendor: q = c_u / (c_u + c_o)). Choosing q from data failed under drift, so we recommend a
   fixed high q.

8. **Is one hour of replay enough?**
   No, not for statistics, and we say so. The replays validate the mechanism with real capacity and real cold
   starts. The statistics come from simulation over full test windows and 248 one-hour windows.

9. **How do you know there is no leakage?**
   Strict chronological 70/15/15 split per dataset, backward-looking features only, normalisation statistics from
   the training split only, model selection on validation only.

10. **Why h = 3 minutes?**
    It matches a realistic cold start (69 s process, about 2 minutes for a VM). We checked h = 6: the hybrid's
    advantage grows to +2.78 pp.

11. **Why is the speedup superlinear? Isn't that impossible?**
    It is possible when the baseline is resource-starved. The Spark history server shows the one-worker run does
    4.3x more work: 25% GC, 2.5 GB spill, 3.7x CPU time, consistent with cache evictions and recomputation in GBT. It
    says the one-worker baseline is bad, not that Spark is magic.

12. **Why is the per-second speedup only 3.09x?**
    Executor work is constant, so the loss is serial driver-side work (Amdahl's law).

13. **Why did the per-minute task not scale?**
    After aggregation there are only 190,080 rows; training on that does not benefit from more executors. ETL still
    scaled 3.30x on four workers.

14. **How much did it cost?**
    EMR scale-out: the per-request runs cost 2.45 USD (1 worker) down to 0.45 USD (6 workers) each, per-second runs
    0.38 to 0.45 USD each (on-demand prices); the earlier per-minute study (ten runs on spot workers) was about
    1.50 USD in total. GPU: the L4 benchmark hour was roughly 0.60 USD; the two cloud replays billed 1.91 and
    1.96 USD. Serving cost: 0.12 USD per million tokens on L4 spot. The repo does not record a single total bill.

15. **Why AWS L4 and not a bigger GPU?**
    Quota: only G-family quota was approved. The L4 is the cheapest NVIDIA GPU that serves a 9B model in FP8, and the
    point is the cold start and the policy, not peak throughput.

16. **Why did reactive do fine on the R9700s?**
    The capacity measured with 512/128 prompts was conservative for the replayed short-output requests, so even one
    replica nearly sufficed (99.54%). That mismatch is what motivated the prefill/decode capacity model, which we
    then used for the L4 replay.

17. **What does the capacity model add?**
    It shows one tokens/min number is wrong by up to 2x: it over-provisions Azure code 2.06x and under-provisions
    BurstGPT by 20%. Capacity depends on request shape: `t = c0 + a*in + b*out + d*in*out`, 5% median error.

18. **What about the 9 and 10 failed requests?**
    Idle keep-alive connections closed by the server (`ServerDisconnectedError`). Equal in both runs, unrelated to
    the policy, excluded from the SLO share, and reported in the paper.

19. **Could the forecast make things worse?**
    Not below reactive: the hybrid always has at least the reactive replica count, so by induction its backlog is
    never larger. The worst case is extra cost, bounded by the forecast's over-shoot.

20. **What did TorchDistributor actually do?**
    Spark builds the 30-step sequences with lag/lead window functions, computes training-only normalisation, and
    writes Parquet shards; TorchDistributor launches N PyTorch processes (barrier mode on a cluster); each rank reads
    its own shards and DDP all-reduces gradients with gloo. 1.62x at 4 processes, MAE unchanged.

21. **Why is DDP only 1.62x?**
    The model is tiny (53,825 parameters) and all ranks share one 8-thread laptop CPU. It demonstrates correctness
    (accuracy preserved) more than raw speed.

22. **Where did the data come from, and is it representative?**
    Public production traces: BurstGPT (a production LLM service) and Microsoft Azure's LLM inference traces from
    2024 (released with DynamoLLM). Two very different workloads (conversation vs code), which is why no single model
    wins.

23. **What would you do with more time?**
    Put the capacity model into the autoscaler; prefer fast-returning replicas at scale-in; replay longer windows
    with larger fleets and more models; tune q against an explicit cost of lateness.

24. **What are the threats to validity?**
    Simulation-based statistics, one-hour replays, one model and GPU type for the capacity model, short Azure test
    sets, BurstGPT's regime shift. (See Section 9.)

25. **Who did what?**
    Pushkal: Spark pipeline (ETL, aggregation, features, MLlib) and the EMR scale-out runs with Spark UI and cost
    analysis; mean and quantile LSTM and TorchDistributor DDP; simulator and hybrid policy; GPU serving, replay
    controller, AWS L4 experiments and capacity model; most of the paper. Joden: forecasting literature and baseline
    selection; feature and split design; the EMR accuracy run and metric checks; spike-error analysis; the
    forecasting-results draft.

26. **Why not use SageMaker or a managed forecasting service?**
    We needed control over the loss function (pinball) and the policy, and the course is about Spark and big-data
    tools. Managed services hide exactly the parts we study.

27. **Is the comparison fair if the hybrid uses more replicas?**
    We always report cost next to SLO. The quantile sweep compares policies on the SLO/cost plane, which is the fair
    comparison; on Azure code the q0.95 forecast alone dominates reactive (99.61% at 0.8% lower cost).

28. **Why did the mean LSTM do well on Azure conversation?**
    The conversation test window is smooth relative to its training data, so a mean forecast plus 1.2 headroom is
    enough there (99.85%). It is the inconsistency across traces (worst on BurstGPT) that makes it unsafe.

29. **Does the result depend on your simulator's scaling to 12 replicas?**
    The scaling sets how many replicas the peak needs, so ceiling effects are comparable across traces. The 20k
    tokens/min BurstGPT simulation (Section 7.3) uses a fixed capacity instead and shows the same ranking problem.

30. **What is the difference between coverage and SLO attainment?**
    Coverage is about the forecast (share of minutes where forecast >= actual). SLO attainment is about the system
    (share of minutes with no backlog). A forecast with 90% coverage still needs the reactive floor for the minutes
    it misses.

---

## 11. Demo script

**Command** (from the repo root, on the presentation laptop):

```
python src/serving/demo.py
```

This starts the dashboard on port 8050 and opens the browser playing back the two recorded AWS L4 runs side by side:
reacting to load on the left, the hybrid on the right. Playback speed is 2 trace minutes per second, so the hour
takes about 30 seconds. Options: `--speed` (minutes per second), `--port`, `--no-browser`.

**What is on screen.** Each panel has a one-line story, four numbers (late responses over 2 s, worst p95 wait,
GPU-minutes, minutes), a top chart "traffic and GPU capacity" (grey traffic, green ready capacity, dashed capacity
including GPUs still booting, forecast) and a bottom chart "how long users wait for the first word (p95)" with the
2 s target line; red shading marks minutes over target.

**What to say and point at.**
1. Before pressing play: "Same traffic, same GPUs, two policies. Left reacts to load; right uses our forecast."
2. **Minute 0 to 2**: on the right, the hybrid already asked for a second GPU at minute 0; it serves from minute 2.
3. **Minute 3**: on the left, reactive sees load rise and asks for the second GPU.
4. **Minutes 3 to 5**: the VM is booting (over two minutes for a cloud GPU); left waits climb above 2 s, peaking at
   3.1 s p95. Red shading appears. Press **space to pause** around minute 5 to 8 and explain.
5. **Minute 5**: reactive's GPU finally serves; the story line reads "waited too long".
6. **End**: 27 late responses vs 1, 131 vs 134 GPU-minutes, about 2% more GPU time (1.91 vs 1.96 USD).

Click "Play from minute 0" to restart. URL options: `?a=<tag>&b=<tag>` pick runs, `play=1`, `speed=2`, `full=1`
adds the GPU-count chart.

**Optional live mode**: `python src/serving/demo.py --live` runs both controllers now against simulated GPUs (3 s
per trace minute, about 3 minutes). Present it only as "the controller running live", never as a measurement: the
simulated server is noisy.

**Fallbacks.**
- If the browser does not open, go to `http://127.0.0.1:8050/?a=aws_l4_reactive&b=aws_l4_hybrid&play=1&speed=2`.
- If port 8050 is busy, use `--port 8051`.
- If the dashboard fails completely, show slide "Demo" (the minute-8 screenshot, `figures/evidence/dashboard_aws_l4_minute8.png`)
  and `figures/replay_aws_l4.png`, and narrate the same story. Chart.js is vendored, so no internet is needed.

---

## 12. Glossary and cheat sheet

### Glossary
- **Autoscaler**: a controller that decides how many replicas to run.
- **Backlog / fluid queue**: demand above capacity carried to the next minute.
- **Catalyst**: Spark SQL optimiser that compiles DataFrame code into RDD stages.
- **Cold start**: time for a new replica to become ready.
- **Coverage**: share of minutes where forecast >= actual.
- **DDP**: PyTorch DistributedDataParallel; data-parallel training with gradient all-reduce.
- **Efficiency E**: speedup divided by workers.
- **EMR**: Amazon's managed Spark/Hadoop cluster service.
- **GC**: JVM garbage collection; a sign of memory pressure when high.
- **Headroom**: safety factor on reactive capacity (1.2).
- **Hybrid policy**: max(reactive, q0.9) replicas.
- **Leakage**: future information reaching training.
- **MAE / RMSE**: mean absolute error / root mean squared error.
- **MLlib**: Spark's machine-learning library.
- **Newsvendor**: classic inventory problem; optimal quantile = c_u / (c_u + c_o).
- **Oracle**: policy that knows the future load; lower bound on cost at 100% SLO.
- **Persistence**: forecast = current value.
- **Pinball loss**: asymmetric loss whose minimiser is a quantile.
- **Prefill / decode**: prompt processing / token-by-token generation.
- **Replica**: one serving process (or VM) on one GPU.
- **Seasonal naive**: forecast = value one day earlier.
- **SLO**: latency target (TTFT at most 2 s).
- **Speedup S**: T(1) / T(p).
- **Spill**: Spark writing data to disk when memory is full.
- **Spot instance**: discounted spare AWS capacity that can be reclaimed or unavailable.
- **TorchDistributor**: Spark's launcher for distributed PyTorch.
- **TTFT / TPOT**: time to first token / time per output token.
- **vLLM**: high-throughput LLM serving engine.

### Numbers to memorise (one page)

| Topic | Number |
|---|---|
| Requests total | 54,739,888 (54.7M) |
| Per-minute experiments | 49.4M requests, 194,400 per-minute buckets |
| Features | 41 token-aware, 16 request-only |
| Split | chronological 70/15/15 |
| Horizon | h = 3 min (6 as check) |
| LSTM | 2x64, 53,825 params, 30-min look-back |
| Best BurstGPT MAE | log RF 2,365 (persistence 2,800, LSTM 2,441) |
| Mean LSTM spikes missed (Azure code) | 70.3% (coverage 49.2%) |
| q0.9 spikes missed (Azure code) | 15.2% |
| q0.9 coverage | 93.2 / 91.4 / 94.6% |
| Best MAE, worst SLO (BurstGPT, 20k cap) | RF-log 93.9% vs reactive 97.7%; LSTM mean 95.6% |
| Hybrid vs reactive SLO | +0.47 / +2.16 / +0.93 pp |
| Hybrid extra replica-hours | 4.8 / 1.6 / 2.6% |
| Azure code: reactive vs hybrid | 97.45% vs 99.61% |
| 248 windows | never worse, +1.06 pp mean |
| h = 6 | reactive 96.0%, hybrid 98.8% (+2.78 pp, +1.7% cost) |
| Oracle Azure code | 100% at 112.5 vs 134.1 replica-hours |
| Quantile sweep | Az. code q0.95: 99.61% at -0.8% cost; BurstGPT q0.99: 99.06% at +47% |
| EMR per-request | S6 = 18.95, 15,510 s to 819 s, 2.45 to 0.45 USD |
| EMR per-second | S6 = 3.09, E6 = 0.52 |
| One-worker work | 4.3x more, 25% GC, 2.5 GB spill |
| ETL throughput | 0.32 to 0.35M rows/s (1 worker) to 1.53M (6) |
| Repeats | 1,484 +- 58 / 823 +- 4 s; spread 4 to 5% / 0.5% |
| DDP | 1.62x at 4 procs, MAE 455.2k to 452.9k |
| L4 cuDNN | BurstGPT LSTM 15.5 s, 8x the Ryzen |
| R9700 vLLM capacity | 193,784 tok/min, cold 69 s |
| L4 vLLM capacity | 80,344 tok/min (41% of R9700), 0.12 USD/M tokens spot |
| Capacity model | 5% median error (34% without interaction), R^2 0.995 |
| Shape mismatch | Azure code over-provisioned 2.06x, BurstGPT -20% |
| VM cold start | 131 to 136 s; recent-stop restart 480 s |
| AWS replay | 27 vs 1 late; 99.40 vs 99.98%; 1.91 vs 1.96 USD |
| Replay timing | hybrid asked min 0 (serving min 2); reactive min 3 (serving min 5), p95 3.1 s |
| R9700 replay | 3 vs 11 decision changes |

---

## 13. Inconsistencies found

> **Status after the paper revision of 13 Dec (commit after 93c9965):**
> - Items 1 and 2 are *not* errors: from unrounded values 134.05 / 131.9 = +1.6% and 98.156 - 97.681 = 0.47 pp. If asked, say Table III rounds replica-hours to one decimal.
> - Item 3 is fixed: the abstract now quotes Table III (95.8% vs 97.7%), and the text says explicitly that the 20k tokens/min simulation differs from Table III's 12-replica-peak scaling.
> - Item 5 is fixed: the results now say "2.3% more replica-minutes and 2.6% more billed cost (1.91 vs 1.96 USD)".
> - The paper also gained training and inference times per model (Section V-A): MLlib trains in 0.5-5 s (LR), 12-25 s (RF), 41-75 s (GBT) and scores in 0.5-2.5 s on 4 workers; the mean LSTM trains in 45-98 s (Azure) / 1,536 s (BurstGPT) and predicts in 0.1-1.0 s.

1. **Hybrid extra replica-hours on Azure code: 1.6% (text, abstract, deck) vs 1.7% (from Table III).** Table III gives
   134.1 / 131.9 = 1.0167, which rounds to 1.7%. The text says 1.6%, probably computed from unrounded values. Either
   fix the text to 1.7% or keep it and expect the question. (The h = 6 case is correctly 1.7%.)
2. **BurstGPT hybrid gain: +0.47 pp (text) vs 98.16 - 97.68 = 0.48 pp (Table III).** Rounding of unrounded values;
   harmless, but an examiner subtracting the table will get 0.48.
3. **Two different BurstGPT simulations quoted side by side.** Section "Mean forecasts under-predict spikes" uses a
   fixed 20k tokens/min capacity (reactive 97.7%, LSTM mean 95.6%), while Table III scales the trace to a 12-replica
   peak (reactive 97.68%, LSTM mean 95.83%). The abstract originally quoted 95.6% vs 97.7%. Both are correct for their setup,
   but the paper never says explicitly that the 20k-capacity numbers come from a different simulation configuration
   than Table III. Worth one clause in the paper; be ready to explain.
4. **L4 cold start numbers in different places.** Table V gives 53 to 66 s (vLLM process restart); the README's
   first benchmark gives a whole-VM start of 147 s; the replay table and abstract give 131 to 136 s (VM start from a
   settled stopped VM). The deck's serving slide shows "53-66 s; VM 147 s" while the replay slide shows 131 to 136 s.
   All are real but measured differently (process vs VM; first boot with cold page cache vs settled VM). The paper
   does not mention the 147 s figure, which is fine, but the deck mixes them.
5. **Cost of the hybrid in the cloud replay: "2.6% more cost" (abstract, conclusion) vs "2.3% more replica-minutes"
   (results).** Both are correct (1.96 / 1.91 = +2.6% billed USD; 134 / 131 = +2.3% replica-minutes), but the paper
   switches units between sections. The dashboard and deck say "about 2%" or "2.6%".
6. **Spark History Server "persistent" UI and CloudWatch**: the EMR table caption mentions metrics "from each run's
   Spark history server and CloudWatch"; fine. No conflict, noted only because the architecture diagram lists both.
7. **PyTorch version: checked, consistent.** The paper says PyTorch 2.14; the installed version is 2.14.0+cpu. `requirements.txt` only pins `torch>=2.1`, which is compatible but looser than what was used.
8. **Replay window request count**: R9700 replay used 3,927 requests (average 2,583 in / 23 out) while the L4 replay
   used 4,536 requests at the "window's request shape (2,549 in / 22 out)". These are different windows or different
   scaling, which the paper states, but the two mean shapes (2,583/23 vs 2,549/22) are close enough that a reader may
   think they should match. Not an error.
9. **Abstract length: checked, fine.** The abstract is about 240 words, inside the IEEE 150 to 250 word guideline.
