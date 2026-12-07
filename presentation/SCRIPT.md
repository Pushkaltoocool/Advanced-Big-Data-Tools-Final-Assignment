# InferFlow progress review: 10-minute script

**Speakers:** Pushkal Vashist (P) and Lee Si Jie Joden (J)
**Structure (matches the instructor's brief):** 2 min topic, gap and related models (P) · 2 min traces, split and AWS setup (P) · 3 min MLlib models and LSTM prototype (J) · 2 min forecasting and speed results (J, then P) · 1 min contributions and remaining work (both)

Times are cumulative. Speak to the slide title first; every title is the takeaway.

---

## 1. Title (P) · 0:00–0:10
"Good morning. We're Pushkal and Joden, and our project is InferFlow: forecasting LLM token load with Spark MLlib and an LSTM on AWS, so GPU replicas are ready *before* a burst arrives."

## 2. The problem in three numbers (P) · 0:10–0:45
- "LLM traffic is bursty. On BurstGPT, the busiest minute has **41 times** the average request rate."
- "Requests are the wrong signal. **86%** of the busiest token minutes are *not* among the busiest request minutes, because one long prompt can cost as much as a hundred short ones."
- "And **a third of all minutes are empty**, so always-on GPUs burn money."
- "A GPU replica takes minutes to load its weights, so an autoscaler that reacts to load is always late. We want to forecast token load at least one cold-start ahead, which we set at 3 minutes."

## 3. Related work and the baselines we adopted (P) · 0:45–1:25
- "We started from **Ahmadpanah et al., IEEE Access 2026**, which scales GPUs reactively on token velocity. We keep their key idea, scale on tokens, and their cost-versus-SLO evaluation."
- "**SageServe** from Microsoft forecasts traffic and solves an ILP to scale VMs ahead of model-load delay, but on private Office 365 traces."
- "**Kumar et al.** use an LSTM for cloud workload forecasting; that sets our LSTM baseline."
- "Our two datasets come from **BurstGPT** and the **Azure 2024 trace** released with DynamoLLM."
- Point at the caption: "None of these compares MLlib models against an LSTM on public LLM token traces, or reports what the training costs on Spark."

## 4. Research gap and our contributions (P) · 1:25–2:00
- "So our gap: a public, reproducible comparison of forecasting models for LLM token load, including spike error and Spark cost."
- "Four contributions: C1 a leakage-safe Spark pipeline; C2 the model comparison, including a token-versus-request ablation; C3 a forecast-driven replica planner; and C4 the EMR scaling and cost study."

## 5. Two public traces, split strictly by time (P) · 2:00–3:00
- "BurstGPT: 5.29 million requests over 121 days. Azure 2024: 44.1 million requests, one week each of code and conversation. That's **49.4 million requests, 2 GB of CSV**, and our Spark job reproduces the published row counts exactly."
- "We aggregate to one-minute buckets and fill empty minutes with zeros, so a lag of five always means five minutes."
- "The split is strictly chronological: 70% train, 15% validation, 15% test, no shuffling. Every feature looks only backwards."
- Point at the chart: "This is important. The BurstGPT test window is **five times quieter** than training: 3.0k tokens per minute against 14.9k. That's a real regime shift, probably a holiday, and it's why we report MAE rather than R²."

## 6. AWS setup (P) · 3:00–4:00
Walk the numbered badges left to right:
- "**(1–2)** Raw traces land unchanged in S3 in Seoul."
- "**(3)** An EMR cluster, Spark 3.5, does the ETL: unify, bucket, and build 41 features: lags, rolling mean, std and max, and time of day."
- "The curated Parquet goes back to S3. **(4)** MLlib trains LR, Random Forest and GBT on the same cluster. **(5)** The LSTM reads the same Parquet."
- "**(6)** Forecasts feed an autoscaling simulator. **(7)** We track step timings and cost per run."
- "The cluster is one m5.xlarge primary plus 1, 2 or 4 m5.xlarge **spot** workers, with idle auto-termination. All the EMR runs together, ten jobs over about two and a half hours, cost roughly **$1.50**."
- "Dashed: on-GPU profiling with g5.xlarge for the final."

**Hand-over:** "Joden will walk through the models."

## 7. What runs today: Spark pipeline and models (J) · 4:00–5:15
- "Everything on this slide is one PySpark script, `inferflow_spark.py`, that runs unchanged on a laptop and on EMR."
- "Features: nine lags, rolling statistics over 5, 15 and 60 minutes, time of day, and the same minute yesterday. The label is total tokens three minutes ahead."
- "Baselines: **persistence**, which is exactly what a reactive autoscaler assumes, and seasonal naive."
- "MLlib: Linear Regression, Random Forest with 60 trees, and GBT with 60 rounds, each trained twice, on raw tokens and on log tokens. Plus a **request-only GBT** as the ablation."
- "Spike metrics: a spike is any test minute above the 95th percentile of training load. We report spike MAE and the share of spikes we under-predict, because under-prediction is what breaks the SLO."
- *(Optional 30-second demo: show the EMR console with the completed steps, and the S3 output folder with the report JSON.)*

## 8. LSTM prototype (J) · 5:15–6:15
- "MLlib has no recurrent models, so the LSTM is PyTorch. It is trained on the **same Spark-built series and the same split**."
- "Two layers, 64 hidden units, a 30-minute look-back of log tokens, requests and time of day, about 54k parameters."
- "On BurstGPT it reaches **MAE 2,421, 14% better than persistence**."
- Point at the chart: "This is the largest spike in the test window. Grey is actual load, blue is GBT, pink is the LSTM. Both models jump *after* the spike, not before it. Across the test window they under-predict **96%** of spikes."
- "On the Azure code trace it is *worse* than persistence, by 26%: one week gives it only 6,000 training minutes, too few for a sequence model."
- "Six epochs took **7 minutes on 8 CPU threads**. That training cost is exactly what we will compare between AWS GPU instances and our own GPU for the final."

## 9. Forecast accuracy (J) · 6:15–7:15
- "Each bar is MAE relative to persistence; left of zero is better. These are the EMR runs, 4 workers."
- "On BurstGPT, the test window is five times quieter than training, so models trained on raw tokens over-predict: **19 to 23% worse** than persistence. Training on log tokens fixes that: **Random Forest on log tokens is 16% better**, and the LSTM 14%."
- "On Azure code, **Random Forest is 17% better**, and linear regression 16%."
- "Our ablation: **request-only GBT is 27% worse than the same GBT with token features**. That confirms the IEEE Access paper's point: scale on tokens, not requests."
- "And the honest finding: every model under-predicts at least 95% of BurstGPT spikes."

**Hand-over:** "Pushkal will show speed and what this means for autoscaling."

## 10. EMR scaling (P) · 7:15–8:15
- "Same 49 million rows, same code, same 12 models; only the number of workers changes. Median of three runs each, nine runs in total."
- "The big-data part scales: the S3 scan and parse goes from **147 seconds on one worker to 45 on four, 3.3 times faster**, at **1.1 million rows per second**."
- "MLlib training doesn't: it goes from about 5 minutes to almost 7. After aggregation, the feature table is only about 190 thousand rows, so adding executors adds shuffle and coordination overhead, and GBT's 60 rounds are sequential."
- "So end to end it stays at about **8 minutes**. The lesson: Spark earns its keep on the raw-trace ETL; the model fits are small-data. For the final we'll scale the data, more traces and finer buckets, rather than the workers."

## 11. Autoscaling simulation (P) · 8:15–9:00
- "Now the question that matters: does a better forecast give better autoscaling? We replay the 18-day BurstGPT test window; each policy picks GPU replicas three minutes ahead."
- "Static provisioning for the training-period peak meets the SLO in 99.9% of minutes, but costs **$3,741**, six and a half times the reactive policy."
- "Reactive scaling, which is persistence, meets the SLO in **97.7%** of minutes for $579. An oracle would get 100% for $569."
- "And the surprise: the models with the *lowest MAE* are the *worst* autoscalers. Random Forest on log tokens drops to **93.9%**. Log-target models predict the typical minute, which is below the mean, so they under-provision."
- "So MAE is the wrong objective for autoscaling. Under-prediction breaks the SLO, over-prediction only costs money. That is why the next step is a quantile, upper-bound forecast."
- "Replica capacity is an assumption until we profile a g5.xlarge; prices are real."

## 12. Individual contributions (both) · 9:00–9:30
- P: "I own the data path and AWS: trace verification, the ETL and aggregation stages, the EMR cluster and scaling runs, and the simulator."
- J: "I own the models: feature design, the MLlib pipelines and log-target variants, the LSTM, and the spike-error analysis."
- "We each wrote and can demo our own code."

## 13. Progress against targets (P) · 9:30–9:45
- "We meet the targets on research, data, implementation and experiments. We're behind on the IEEE draft, about 15% against 25%: the outline and method sections are written."

## 14. Remaining work (J) · 9:45–10:00
- "By the 15th: a quantile, spike-aware forecast so the planner stops under-provisioning; 1- and 5-minute horizons; and GPU profiling to replace the assumed replica capacity. That will also give us a measured comparison of AWS GPU instances against our own GPU: time and dollars per epoch, and elasticity."
- "Thank you. We're happy to take questions."

---

## Likely questions

- **Why is R² negative on BurstGPT?** The test window has 5× lower variance than training; R² is computed against that small variance. Even persistence has R² −0.24. MAE is the meaningful metric.
- **Why not tune hyper-parameters?** Fixed, stated hyper-parameters for this review. Tuning uses the validation split, and it's planned.
- **Is the LSTM comparison fair?** Same buckets, same horizon, same chronological split, same test minutes; the LSTM uses a 30-minute window, the MLlib models use up to 60-minute features.
- **Why spot instances?** Same m5.xlarge hardware at about a quarter of the price; with idle auto-termination, each experiment costs cents.
- **Why does training scale poorly?** ~190k feature rows fit on one node; per-task shuffle and coordination overhead dominates, and GBT rounds are sequential. The S3 scan of 49.4M rows is where workers help (3.3× on 4).
- **Why does the best-MAE model autoscale worst?** A log-target model predicts roughly the median minute, which is below the mean during bursts, so it under-provisions. MAE treats over- and under-prediction alike; an SLO does not.
- **Why 20k tokens/min per replica?** At 60k the quiet test window fits in one replica for every policy, so nothing can be compared. 20k is an assumption, stated on the slide; the ranking is the same at 5k, 10k and 20k. GPU profiling will replace it.
- **What did it cost?** About $1.50 of EMR for all ten runs (spot core nodes, auto-termination).
- **How do you pick 3 minutes?** It is the assumed replica cold start (loading weights); the final will measure it on g5.xlarge.
