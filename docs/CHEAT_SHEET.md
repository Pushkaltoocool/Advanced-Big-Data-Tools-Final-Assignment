# InferFlow: One-Page Cheat Sheet

**Problem.** LLM load is bursty in *tokens*, and a GPU replica takes 69 s (R9700) to 131–147 s (AWS L4 VM) to start. Reactive scaling is one cold start late, so autoscaling must act on a forecast.

**Finding.** The best-MAE forecast gives the *worst* autoscaler. The fix: a 0.9-quantile LSTM (pinball loss) plus the **hybrid** = max(reactive, ⌈q̂0.9 / c⌉). It is never below reactive, by induction on the queue.

## Data

- **54,739,888 requests:** BurstGPT v2 plus Azure LLM Inference 2024 (code and conversation, 1 week each).
- **194,400** per-minute buckets from 49.4M requests.
- **Features:** 41 token-aware, 16 request-only.
- **Split:** 70/15/15 chronological. **Horizon:** h = 3 min (6-min check).

## Forecasting (test MAE, h = 3)

- **BurstGPT:** RF-log best at 2,365 (persistence 2,800); LSTM 2nd at 2,441.
- **Azure code:** RF, LR and LSTM within 1.2%, about 16% below persistence.
- **Azure conversation:** only LR-log beats persistence.
- **Token-aware features:** GBT MAE −21.1% / −1.4% / −60.5%.
- **Mean LSTM:** coverage 49.2%, misses 70.3% of spikes. **q0.9 LSTM:** coverage 91.4%, misses 15.2%.

## Autoscaling (SLO attainment, % of minutes)

| | Reactive | Hybrid | Δ | Extra replica-h |
|---|---|---|---|---|
| BurstGPT | 97.68 | 98.16 | +0.47 pp | +4.8% |
| Azure code | 97.45 | 99.61 | +2.16 pp | +1.6% |
| Azure conv. | 98.53 | 99.46 | +0.93 pp | +2.6% |
| Azure code, h = 6 | 95.98 | 98.76 | +2.78 pp | +1.7% |

- **BurstGPT at 20k tok/min:** reactive 97.7; mean LSTM 95.6; GBT 95.5; LR 96.0; RF 93.9 (best MAE, worst SLO).
- **248/248** one-hour windows hybrid ≥ reactive (mean +1.06 pp).
- **Oracle:** 112.5 vs hybrid 134.1 replica-h.

## EMR scaling (EMR 7.12, Spark 3.5.6, m5.xlarge, 0.284 USD/node-h)

| p | Per-request T (s) | S | E | USD | Per-second T (s) | S | E |
|---|---|---|---|---|---|---|---|
| 1 | 15,510 | 1 | 1 | 2.45 | 2,537 | 1 | 1 |
| 3 | 1,496 | 10.37 | 3.46 | 0.47 | 1,203 | 2.11 | 0.70 |
| 4 | 1,129 | 13.73 | 3.43 | 0.45 | 960 | 2.64 | 0.66 |
| 5 | 960 | 16.15 | 3.23 | 0.46 | 863 | 2.94 | 0.59 |
| 6 | 819 | 18.95 | 3.16 | 0.45 | 821 | 3.09 | 0.52 |

- **Throughput (per-request):** 3.5k → 66.9k rows/s. **ETL:** 0.33M → 1.53M rows/s.
- **Superlinear cause, p = 1:** executor time 57.2k vs 12.9k s; GC 25% vs 11%; spill 5.1 GB memory and 2 GB disk; CPU 89% vs 56%.
- **Repeats:** p = 3 is 1,484 ± 58 s; p = 6 is 823 ± 4 s.
- **Per-minute task:** 485 / 472 / 497 s on 1, 2, 4 workers (no speedup).
- **DDP:** 63.8 → 53.2 → 39.3 s on 1, 2, 4 processes (1.62×); MAE 455k → 453k.

## GPU serving (Qwen3.5-9B, vLLM)

- **SLO:** p95 TTFT ≤ 2 s and p95 TPOT ≤ 0.1 s.
- **Capacity:** R9700 193,784 tok/min; L4 (FP8) 80,344, which is 41% of the R9700, i.e. R9700 = 2.4×.
- **L4 cost:** $0.12 per M tokens at spot ($0.58/h); $0.25 on-demand.
- **Capacity model:** t = c0 + a·in + b·out + d·in·out; 5% median error (34% without the d term). A single capacity misjudges replicas by 2.06× (Azure code over) and −20% (BurstGPT under).
- **AWS replay:** 3 × g6.2xlarge, 4,536 requests, VM start 131–136 s. Late requests 27 vs 1 (99.40% vs 99.98% on time), +2.6% cost (+2.3% replica-min). Reactive p95 TTFT peaked at 3.1 s.

## Demo
`python src/serving/demo.py` opens http://127.0.0.1:8050 → press "Play from minute 0". Full runbook: `docs/DEMO.md`.
