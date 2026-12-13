# InferFlow: Q&A Preparation

*Likely examiner questions with short spoken answers (20 to 40 seconds each). **P** = Pushkal answers first, **J** = Joden answers first; the other person may add. If you don't know, say: "We did not measure that, but our expectation is …" Never invent a number.*

---

## A. The idea

**Q1. What is the one-sentence contribution? (J)**
For LLM autoscaling, a forecast that is more accurate on average can give a worse autoscaler. Forecasting the 0.9 quantile and never going below reactive scaling fixes it: it improved SLO attainment on all three traces in simulation and cut late requests from 27 to 1 on real AWS GPUs.

**Q2. Why not just keep extra GPUs running all the time? (P)**
That works but is expensive. A fixed over-provisioned fleet pays for peak capacity all day. Our hybrid adds only 1.6 to 4.8% replica-hours over reactive scaling. The oracle shows the remaining saving potential: 112.5 instead of 134.1 replica-hours on Azure code.

**Q3. Why is reactive scaling "one cold start late"? (P)**
It sizes the fleet from the load it sees now. A new replica needs 69 s on our R9700 and 131 to 136 s for an AWS VM, so the capacity arrives after the spike has already built a queue.

**Q4. Why tokens and not requests? (J)**
GPU work is proportional to prompt and output tokens. Request counts hide that one request can be 100 times another. GBT with token-aware features had 21%, 1.4% and 60.5% lower MAE than with request-only features.

## B. Data and method

**Q5. How did you avoid data leakage? (J)**

- A strict chronological split per series: 70/15/15.
- All features look backwards only.
- LSTM normalisation statistics are computed on the training split only.
- The target is the load h minutes ahead, never the current minute.

**Q6. Why a 3-minute horizon? (J)**
It matches the cold start. The forecast must cover the time a new replica needs to become ready. We checked 6 minutes as a sensitivity test, and the hybrid's advantage grew to 2.78 pp.

**Q7. Why didn't you use MLlib for the quantile model? (P)**
Spark MLlib's tree regressors only support squared or absolute loss, not an arbitrary quantile, so we used PyTorch with the pinball loss. MLlib is still used for the ETL, the features and the three mean-forecast models.

**Q8. What is the pinball loss? (J)**
For quantile τ, under-prediction is weighted by τ and over-prediction by 1−τ. At τ = 0.9, under-predicting costs nine times more, so the minimiser is the conditional 90th percentile.

**Q9. Why is the hybrid "provably" never worse than reactive? (P)**
Every minute, hybrid replicas ≥ reactive replicas, so hybrid capacity ≥ reactive capacity. The queue update is B(t) = max(0, B(t−1) + demand − capacity). By induction, if B_hyb(t−1) ≤ B_react(t−1) and capacity is at least as large, then B_hyb(t) ≤ B_react(t). A smaller queue means it never misses a minute that reactive meets.

**Q10. Why did the best-MAE model give the worst autoscaler? (J)**
MAE is symmetric, but the cost of a scaling mistake is not. A mean or median forecast is below the actual load about half the time, and mostly at spikes: the log-target RF under-predicts at least 94.7% of BurstGPT spike minutes. A short minute builds a queue that lasts.

**Q11. Is the simulator realistic? (P)**
It is a fluid queue with a fixed tokens/min capacity per replica. That is a simplification, which is why we did two more things:

- Measured a prefill/decode capacity model: 5% median error, and it shows a single capacity can be off by 2.06×.
- Replayed real traffic on real GPUs. Both are in the paper.

## C. Spark and big data

**Q12. Why Spark at all? (P)**
54.7 million rows (about 2.2 GB of CSV) is slow and memory-hungry in single-machine pandas once you add a zero-filled time grid, joins, window functions and tree ensembles over 38M training rows. Our one-worker run shows this: it ran out of memory and took 4.3 hours. Spark gives distributed ETL, window functions for features, and MLlib on the same DataFrames. The same script runs on a laptop (local[8]) and on EMR.

**Q13. Which Spark features did you use? (P)**

- DataFrames compiled by Catalyst into RDD stages.
- groupBy aggregation into 60-second buckets.
- A generated, zero-filled time grid with a join.
- Window functions (lag, rolling stats) for features.
- MLlib LR, RF and GBT.
- Parquet output.
- TorchDistributor to launch PyTorch DDP.
- The Spark History Server and Spark UI for metrics.

**Q14. Why is the speedup superlinear (18.95× on 6 workers)? (P)**
The one-worker baseline is memory-starved. The 38M cached training rows do not fit in two 4.5 GB executors, so the run spills 5.1 GB from memory and 2 GB to disk, spends 25% of its time in GC, and GBT recomputes evicted partitions. Total executor time is 57k s on one worker against about 13k s on more workers. From five workers there is no spill. It is a slow baseline, not better parallelism.

**Q15. Why is the per-second task only 3.09×? (P)**
Its total executor time is constant, 3.3 to 3.4k s in every run, so executors are not wasting work. The remainder is serial driver-side work and the aggregation stage, which does not parallelise. That is Amdahl's law.

**Q16. Why does the per-minute task not speed up at all? (P)**
After aggregation only about 190k rows remain. That is too little work to split, so overheads dominate (485, 472 and 497 s on 1, 2 and 4 workers).

**Q17. How did you compute cost? (P)**
(p + 1 nodes, including the primary) × runtime × 0.284 USD per node-hour on-demand for m5.xlarge in Seoul. The per-request job costs $2.45 on one worker and $0.45 on six, so the bigger cluster is cheaper because it finishes 19× sooner.

**Q18. How reliable are your timings? (P)**
We ran three repeats at three and six workers. Standard deviation is 4 to 5% at three workers (1,484 ± 58 s) and 0.5% at six (823 ± 4 s). The other worker counts were single runs, which is listed as a limitation.

**Q19. Why only 1.62× for DDP on 4 processes? (J/P)**
The model is small (53,825 parameters), so all-reduce communication is a large share of each step, and on the laptop all four ranks share one 8-thread CPU. Accuracy is unchanged (MAE 455k → 453k, under 0.6%), which is the important result.

## D. GPUs and the real replay

**Q20. Why vLLM and Qwen3.5-9B? (P)**
vLLM is the standard high-throughput open-source serving engine (paged attention, continuous batching). A 9B model fits on one 24 GB L4 in FP8 and on one 32 GB R9700, so one replica equals one GPU.

**Q21. How did you define capacity? (J)**
The highest token rate where p95 time-to-first-token ≤ 2 s and p95 time-per-output-token ≤ 0.1 s, measured with our load generator. R9700: 193,784 tok/min. L4: 80,344 tok/min.

**Q22. What happened in the AWS replay? (P)**
We used three g6.2xlarge L4 VMs (one on-demand, two spot), one hour of Azure code, 4,536 requests.

- The hybrid's forecast requested a second VM at minute 0, and it served from minute 2.
- Reactive requested at minute 3, and p95 TTFT hit 3.1 s while that VM booted.
- Result: 27 late requests vs 1 (99.40% vs 99.98% on time), for 2.6% more cost.

**Q23. Isn't one hour too little evidence? (J)**
Yes, and we say so in the limitations. The replay shows that the mechanism works on real hardware with real cold starts; the statistics come from simulation (248 windows, three traces).

**Q24. What surprised you in the cloud? (P)**
Cold starts are long and unreliable. One VM start failed for lack of spot capacity, and restarting a VM stopped minutes earlier took up to 8 minutes. So scale-in should prefer replicas that can come back fast.

## E. Critique and future work

**Q25. What would you do next? (J)**

- Put the prefill/decode capacity model inside the autoscaler.
- Scale in replicas that can return fast.
- Run longer cloud replays with larger fleets.

**Q26. Why not tune the quantile automatically? (J)**
We tried. Choosing q on the first half of the test data picked 0.5 on two traces, and that failed on the second half because of drift. A fixed high quantile with the reactive floor was safer.

**Q27. BurstGPT's test window is quieter than training. Doesn't that bias results? (J)**
Yes. The test window averages about 3.0k tok/min against 14.9k in training, a regime shift. We report it openly. It is also why the hybrid's reactive floor matters: it protects against a forecast that is off because of drift.

**Q28. Who did what? (both)**

- **Pushkal:** Spark pipeline and EMR scale-out, LSTM and DDP, simulator and hybrid policy, GPU serving, replay, AWS.
- **Joden:** forecasting literature and baselines, feature and split design, EMR accuracy run, spike-error analysis and the forecasting-results draft.
