# InferFlow: Forecasting LLM Token Load with Spark MLlib and LSTM for Predictive GPU Autoscaling on AWS

*IEEE conference draft: outline with method and experimental-setup sections drafted. Results sections are placeholders until the final runs (15 Dec 2026).*

Authors: Pushkal Vashist (202608447), Lee Si Jie Joden (202608439)

---

## Abstract (draft)

LLM inference load is bursty, and it is bursty in tokens rather than in requests: on the public BurstGPT trace, 86% of the busiest token minutes are not among the busiest request minutes. GPU replicas take minutes to start, so a reactive autoscaler is always late. We build a Spark pipeline on AWS EMR that turns 49.4M public LLM requests (BurstGPT v2.0 and the Azure LLM Inference 2024 trace) into a per-minute token-load series and compares persistence, seasonal-naive, Spark MLlib Linear Regression, Random Forest and Gradient-Boosted Trees, and a PyTorch LSTM for 3-minute-ahead forecasting under a strictly chronological split. We report MAE, RMSE, spike error, training and inference time, and EMR strong scaling at 1, 2 and 4 workers, and we feed the forecasts to a trace-driven autoscaling simulator that estimates SLO attainment and GPU cost. *[headline numbers to be filled from final runs]*

## I. Introduction
- LLM serving cost is dominated by GPU-hours; over-provisioning wastes money, under-provisioning breaks latency SLOs.
- Model weights take minutes to load, so scaling must act on a forecast at least one cold-start ahead.
- Token load, not request count, determines GPU work (prefill + decode).
- Contributions C1–C4 (data pipeline, forecasting comparison, forecast-driven replica planner, AWS scaling/cost study).

## II. Related work
- Reactive token-aware autoscaling: Ahmadpanah, Sahafi, Erfani, IEEE Access 14 (2026), doi:10.1109/ACCESS.2026.3677249.
- Forecast-aware scaling: Jaiswal et al., SageServe, Proc. ACM Meas. Anal. Comput. Syst. (2025), arXiv:2502.14617.
- LSTM workload forecasting for clouds: Kumar, Goomer, Singh, Procedia Computer Science 125 (2018) 676–682.
- Workload traces: Wang et al., BurstGPT, arXiv:2401.17644; Stojkovic et al., DynamoLLM, HPCA 2025 (Azure LLM Inference 2024 trace).
- Gap: no public study compares MLlib models with an LSTM on public LLM token traces, reports spike error, or measures the Spark training cost of doing so.

## III. Data and pipeline (drafted)

**Traces.** BurstGPT v2.0 files 1–2: 5,288,173 requests over 121 days (relative timestamps; columns: model, request tokens, response tokens, log type; failed requests have zero response tokens, 99,666 in total). Azure LLM Inference 2024: 16,803,695 code and 27,303,999 conversation requests, one week each (absolute timestamps, context and generated tokens). Total 49.4M requests, 2.0 GB CSV, stored unchanged in Amazon S3.

**ETL (Spark).** Both families are unified to `(dataset, ts, in_tok, out_tok, failed, model)`. Requests are bucketed into 60 s intervals per dataset; empty intervals are zero-filled from a generated grid so that a lag of *k* always means *k* minutes. Row counts are verified against `wc -l` of the raw files.

**Features.** For bucket *t*: total tokens, requests, input and output tokens, failures, GPT-4 share; lags 1, 2, 3, 4, 5, 10, 15, 30, 60 of tokens and requests; rolling mean, standard deviation and max of tokens over 5, 15, 60 minutes; rolling mean of requests; time-of-day sine/cosine; day index mod 7; tokens in the target slot one day earlier. Label: total tokens at *t + h*, *h* = 3 minutes (one replica cold start). 41 token-aware features; 16 request-only features for the ablation.

**Split.** Per dataset, strictly by time: first 70% train, next 15% validation, last 15% test. No shuffling; all window features look only backwards, so no test information reaches training. BurstGPT's test window (days 103–121) carries 5× less load than training (mean 3.0k vs 14.9k tokens/min), a realistic regime shift.

## IV. Models (drafted)
- **Persistence**: ŷ(t+h) = y(t). Equivalent to a reactive autoscaler.
- **Seasonal naive**: ŷ(t+h) = y(t+h−1440).
- **MLlib Linear Regression** (L2, λ = 0.01), **Random Forest** (60 trees, depth 10, subsample 0.8), **GBT** (60 rounds, depth 6, step 0.1); each with raw target and with log1p features and target (prediction = expm1).
- **Request-only GBT**: same model, request features only (token-vs-request ablation).
- **LSTM** (PyTorch, CPU): 2 layers, 64 hidden units, dropout 0.1, 30-minute look-back of log1p tokens, requests, input/output tokens and time of day; standardised log1p target; AdamW, best epoch by validation MAE. Not native MLlib: trained on the same Spark-built series and split.

## V. Metrics (drafted)
- Accuracy: MAE, RMSE, R² on the test window; spike MAE and fraction of spikes under-predicted, where a spike is a test minute at or above the 95th percentile of training load.
- Speed: wall-clock per stage (S3 scan + parse, aggregation, features, training), training and inference rows/s; speed-up and efficiency vs 1 worker.
- Cost: EMR $ per run (instance-hours × on-demand/spot price + EMR fee).

## VI. Experimental setup on AWS (drafted)
- Region ap-northeast-2. EMR 7.12 (Spark 3.5), 1 × m5.xlarge primary (on-demand) + 1, 2 or 4 × m5.xlarge core workers (spot), 2 executors per worker × 2 cores × 4.5 GB, dynamic allocation off, training data repartitioned to 2 tasks per core.
- Identical input (S3 CSV), code and model set at every worker count; 3 repeats per configuration, median reported.
- Reference: the same job on one laptop (8 logical cores, `local[8]`).
- Simulator: replica capacity 60k tokens/min (assumption, to be replaced by g5.xlarge profiling), 20% headroom, 3-minute cold start, fluid queue; GPU price g5.xlarge $1.237/h (Seoul, AWS Pricing API).

## VII. Results *(placeholders)*
- A. Forecast accuracy (Table: both traces, all models).
- B. Spike behaviour.
- C. EMR scaling and cost (Figure: stage runtimes; speed-up).
- D. Autoscaling simulation (Figure: cost vs SLO attainment).

## VIII. Discussion and limitations *(placeholders)*
- Regime shift in BurstGPT's test window; one-week Azure traces give a 1-day test set.
- Simulator capacity is assumed until GPU profiling.

## IX. Conclusion *(placeholder)*
