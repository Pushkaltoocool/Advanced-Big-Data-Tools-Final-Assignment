# InferFlow: Presentation Script (word for word)

**Group 03.** Pushkal Vashist (202608447) and Lee Si Jie Joden (202608439).
**Course:** Advanced Big Data Tools, Woosong University, Dr. Nadeem Iqbal.
**Length:** 20 minutes, 30 slides.

## How to use this script

**Speaking rate.** Each block is timed at about 140 words per minute, which is a calm pace. The clock at the end of each heading is where you should be when that slide ends.

**Speaker swaps.** The speakers swap four times. The outgoing speaker always says a handover line naming the partner, so there is no awkward silence.

**Text formatting:**

- **Bold** text is a number worth stressing.
- *[Brackets in italics]* are actions, not words to say.
- Point at the slide when the script says *[point]*.

**If you are running long,** cut in this order:

1. Slide 14 (just say the bridge sentence).
2. Slide 17, Throughput (one sentence).
3. Slide 22, Platforms (one sentence).

**Speaker split:**

| Part | Slides | Speaker | Time |
|---|---|---|---|
| A. Problem and pipeline | 1–5 | Pushkal | 3:20 |
| B. Forecasting and the main finding | 6–13 | Joden | 6:20 |
| C. Big-data scaling on EMR | 14–21 | Pushkal | 4:20 |
| D. GPU serving | 22–24 | Joden | 1:45 |
| E. Real cloud replay and demo | 25–26 | Pushkal | 2:05 |
| F. Takeaway and limitations | 27–28 | Joden | 1:10 |
| G. Conclusion and contributions | 29–30 | Pushkal | 1:00 |

Pushkal speaks for about 10:45 and Joden for about 9:15.

---

## PART A: PUSHKAL

### Slide 1: InferFlow (title) · 0:30

Good morning, Professor Iqbal, and everyone. We are Group 03. I am Pushkal Vashist, and this is my partner, Lee Si Jie Joden.

Our project is called **InferFlow**. In one sentence: we use Spark on AWS to learn the traffic patterns of large language model services from **54.7 million** real requests, and we use those forecasts to decide how many GPUs to run.

This talk follows our six-page IEEE conference paper. The paper, the code and every result are in our public GitHub repository.

### Slide 2: The problem · 1:25

Why is this hard? Think of a service like ChatGPT. Two things make it harder to scale than a normal website.

First *[point at 01]*: the work in a request is measured in **tokens**, the pieces of words the model reads and writes. A short question and a long essay are both "one request", but the essay costs the GPU a hundred times more. So GPU demand follows tokens, not the number of requests.

Second *[point at 02]*: a new GPU server is not instant. It has to start and load gigabytes of model weights. On our GPU this takes about **69 seconds**, and in the cloud more than two minutes.

So *[point at 03]*: a normal autoscaler, which we call reactive, waits until load is high and then adds a server. It is always one cold start too late. To be on time, you have to act on a **forecast**.

*[point at 04]* And no public study has compared big-data learners with a deep model on this problem, or asked what the forecast's loss function does to autoscaling. That is our gap.

### Slide 3: Data pipeline · 2:15

This is our pipeline, and it is all Spark.

The raw data, two public trace families with 54.7 million requests, sits unchanged in **Amazon S3**. One PySpark script runs it, the same script on a laptop and on AWS EMR.

Step one, **ETL**: we unify both trace families into one schema and check the row counts.

Step two, **aggregate**: we group requests into 60-second buckets and fill empty minutes with zero, so "five minutes ago" really means five minutes ago.

Step three, **features**: 41 token-aware features, such as lags, rolling averages, time of day, and the load one day earlier. We also build 16 request-only features as a comparison.

Then the **models**: Spark MLlib trains on the DataFrames, the LSTM reads Parquet, and the forecasts drive the **autoscaler**.

### Slide 4: System architecture · 3:00

Here is the whole system on AWS. Follow the numbers.

*[point as you go]* **One**, the traces land in S3. **Two**, EMR runs Spark on one to six workers. **Three**, Spark writes clean Parquet back to S3. **Four**, CloudWatch and the Spark History Server record every run, which gives us our performance metrics.

**Five**, the LSTM trains with distributed PyTorch and the simulator runs. **Six to eight**, a controller starts and stops real GPU servers, NVIDIA L4s on AWS and our local AMD R9700s. **Nine**, everything feeds the dashboard you will see in the demo.

### Slide 5: Datasets · 3:20

The data in numbers: **54.7 million** requests from BurstGPT and the Azure LLM Inference 2024 traces. Spark turns them into **194,400** per-minute buckets.

Joden will now explain how we split the data and what the forecasting models found.

---

## PART B: JODEN

### Slide 6: Data split and models · 4:15

Thank you, Pushkal.

With time-series data, the biggest danger is cheating by accident: letting the model see the future. So we split every series strictly by time. The first **70 percent** of minutes are for training, the next **15** for validation, and the last **15** for testing. Every feature looks only backwards.

The model predicts the token load **three minutes ahead**, because that matches the cold start. We also check six minutes.

We compare five families *[point left to right]*:

- **Persistence**: "the next minutes will look like now." This is exactly what a reactive autoscaler assumes.
- **Seasonal naive**: "the same minute yesterday."
- Three **Spark MLlib** models: linear regression, random forest and gradient-boosted trees.
- A **PyTorch LSTM**, a neural network that reads the last 30 minutes.

### Slide 7: Distributed LSTM training · 5:00

PyTorch is not part of Spark, so the two meet at a Parquet boundary.

Spark builds the training sequences with window functions: the 30-minute look-back and the label. It computes the mean and standard deviation on the **training split only**, so no test information leaks in, and writes normalised Parquet shards.

Then **TorchDistributor** starts several PyTorch processes. Each process reads its own shards. **DistributedDataParallel** averages the gradients between processes after every step, using the gloo all-reduce.

So the LSTM is trained data-parallel, just like Spark processes data in parallel.

### Slide 8: Forecast accuracy · 5:50

These are the accuracy results: mean absolute error on the test set, three minutes ahead. Lower is better.

The honest answer is that no single model wins everywhere.

- On **BurstGPT**, the log-target random forest is best, at **2,365** tokens per minute against 2,800 for persistence, and the LSTM is second.
- On **Azure code**, random forest, linear regression and the LSTM are within about one percent of each other, all about **16 percent** better than persistence.
- On **Azure conversation**, only linear regression beats persistence.

One more result: the **token-aware features matter**. Gradient-boosted trees with them are up to **60 percent** more accurate than with request counts alone.

### Slide 9: Forecasts vs. spikes · 6:35

But average accuracy hides a problem. Look at this plot of the Azure code test window *[point at the dark line]*: actual load in dark, and the forecasts.

A model trained to minimise average error predicts the middle of the distribution. So it is too low about half the time, and it is too low exactly at the **spikes**.

The mean LSTM's forecast is at least the real load in only **49.2 percent** of minutes, and it under-predicts **70.3 percent** of spike minutes *[point at the number]*.

Now look at the quantile LSTM *[point at 15.2%]*. It misses only **15.2 percent** of spikes. I will explain what it is in a moment.

### Slide 10: Accuracy vs. autoscaling · 7:25

This is the central finding of our project.

We fed each forecast into an autoscaler and simulated BurstGPT. Simply reacting to the current load meets the service target in **97.7 percent** of minutes *[point at the first bar]*.

Every autoscaler driven by a mean forecast did **worse**: the LSTM 95.6, gradient-boosted trees 95.5, linear regression 96.0. And the random forest, the model with the **best accuracy** on this trace, gave the **worst** autoscaler: **93.9 percent**.

So the most accurate forecast produced the worst scaling. Why? Because mistakes are not symmetric. Having one GPU too few for a minute builds a queue that users feel. Having one too many costs a little money. Being right on average is the wrong goal.

### Slide 11: Quantile forecast and hybrid policy · 8:20

Our fix has two parts, and neither one needs a new model.

**Part one** *[point at box 1]*: we train the same LSTM with a different loss, the **pinball loss** at tau equals 0.9. Under-predicting costs nine times more than over-predicting. So instead of the middle, the model learns the **90th percentile**: a load that is exceeded only one minute in ten.

**Part two** *[point at box 2]*: the **hybrid policy**. Every minute, we run the larger of two numbers: the replicas reactive scaling wants now, and the replicas the 90th-percentile forecast says we will need.

Because the hybrid always has at least as many replicas as reactive, its queue can never be longer. We prove this by induction in the paper. So the forecast can only add capacity early. It can never make things worse.

We test it in a fluid-queue simulator: each minute, the queue grows by the demand and shrinks by the capacity, and a minute meets the target if the queue is empty.

### Slide 12: Simulation results · 9:00

And it works on all three traces *[point at each number]*:

- **plus 0.47** points on BurstGPT, 98.16 against 97.68 percent;
- **plus 2.16** on Azure code;
- **plus 0.93** on Azure conversation;
- for only **1.6 to 4.8 percent** more GPU-hours.

We also tried every quantile from 0.5 to 0.99. A higher quantile gives a higher service level and a higher cost, so the quantile works like a price knob for reliability.

### Slide 13: Robustness checks · 9:40

Is this just one lucky window? We cut the Azure code test set into **248** one-hour windows. The hybrid was **never** worse than reactive in any of them, and was better by about one point on average.

With a slower, six-minute cold start, the gap grows to **2.78** points. The slower the GPUs start, the more a forecast is worth.

The perfect-knowledge oracle needs 112.5 GPU-hours instead of our 134.1. So better forecasts could still save money, but the hybrid already gives the safety guarantee.

Pushkal will now show how the Spark pipeline scales on AWS EMR.

---

## PART C: PUSHKAL

### Slide 14: Scaling Spark on EMR · 10:15

Thank you, Joden. Now the big-data part.

We ran the full 54.7 million requests on AWS EMR with **one to six** workers, and repeated the three- and six-worker runs three times each. We measured two tasks: a **per-request** model with about 38 million training rows, and a **per-second** series with 21 million buckets. The next slides take the rubric's metrics one at a time. First, why one result looks too good.

### Slide 15: Why the speedup is superlinear · 11:00

The per-request task got **faster than linear**: almost 19 times faster with six workers. That should be impossible, so we investigated, using the Spark History Server and CloudWatch.

*[point left]* On one worker, total executor time is **57 thousand** seconds, against about **13 thousand** on three to six workers. A quarter of the one-worker time is garbage collection.

*[point right]* The Spark UI shows why. The 38 million training rows do not fit in memory on one worker: it spills **5.1 gigabytes** from memory and 2 to disk, and the gradient-boosted trees keep recomputing evicted data. From five workers, there is no spill.

So the superlinear speedup comes from a memory-starved baseline, not from magic.

### Slide 16: Execution time · 11:30

Metric one, **execution time** in seconds, for complete end-to-end runs.

The per-request task drops from **15,510** seconds, over four hours, to **819** seconds on six workers. The per-second task drops from **2,537** to **821**. The error bars are from three repeats, and they are tiny: under 5 percent at three workers and half a percent at six.

### Slide 17: Throughput · 12:00

Metric two, **throughput**: 54.7 million records divided by the time.

Per-request goes from **3.5 thousand** to **66.9 thousand** records per second, and per-second from 21.6 thousand to 66.7 thousand. The ETL stage alone scales almost linearly, up to **1.53 million** rows per second.

### Slide 18: Speedup · 12:30

Metric three, **speedup**: the one-worker time divided by the p-worker time. The dashed line is ideal.

Per-request is far above ideal at **18.95** times, for the memory reason I just explained. Per-second reaches **3.09** times, below ideal. The per-minute task stays at about **1**, because after aggregation only 190 thousand rows are left, so there is not enough work to share.

### Slide 19: Efficiency · 13:00

Metric four, **efficiency**: speedup divided by the number of workers.

Per-request stays above **3** because its baseline is so slow. Per-second falls from **0.70 to 0.52**. Its total executor time is constant in every run, so the lost efficiency is serial work on the driver, not wasted workers.

### Slide 20: Resources and cost · 13:30

Metric five, **resources and cost**.

*[point at top left]* The surprise is cost: the per-request run costs **2.45 dollars** on one worker and only **45 cents** on six. The bigger cluster is **cheaper**, because it finishes nineteen times sooner.

Garbage collection falls from **25 to 11 percent**, disk spill disappears from five workers, shuffle stays at 4 to 5 gigabytes, and average CPU falls from **89 to 56 percent** as the cluster grows.

### Slide 21: DDP training speed · 14:00

Finally, the distributed LSTM. With one, two and four PyTorch processes, training time falls from **63.8** to **39.3** seconds, which is **1.62** times faster. Accuracy changes by under **0.6 percent**, so distributed training keeps the quality. It is sub-linear because the model is small and all processes share one laptop CPU.

Joden will now cover the GPU side.

---

## PART D: JODEN

### Slide 22: Platforms · 14:25

We used three platforms: **AWS** for EMR and NVIDIA L4 GPUs, a **local server** with two AMD R9700 GPUs, and a **laptop**. The laptop cannot serve a 9-billion-parameter model fast enough at all: under two words per second.

### Slide 23: GPU serving · 15:05

We served the **Qwen3.5-9B** model with **vLLM** and measured capacity: the most tokens per minute a GPU can handle while still answering within **2 seconds** for the first word.

One R9700 handles **194 thousand** tokens per minute, about **2.4 times** an AWS L4. But the L4 is cheap: **12 cents per million tokens** at the spot price.

The warning sign is the cold start: starting a stopped cloud VM took **147 seconds**, and once it failed completely because AWS had no spare spot capacity.

### Slide 24: Capacity model · 15:45

Our simulator treats a GPU's capacity as one number. But on a GPU, reading the prompt happens in parallel and writing the answer happens one token at a time, so the mix matters.

We measured the L4 on a grid of prompt and answer lengths: capacity ranges from 24 thousand to 199 thousand tokens per minute. A small formula with an interaction term fits it with a **5 percent** median error. Using one fixed capacity would give Azure code **twice** the GPUs it needs, and BurstGPT **20 percent too few**.

Pushkal will now show the real cloud experiment and the demo.

---

## PART E: PUSHKAL

### Slide 25: Replay on AWS GPUs · 16:35

Thanks. Simulations make assumptions, so we tested on real hardware.

We replayed one real hour of Azure code traffic, **4,536 requests**, against three AWS L4 GPU servers running vLLM. Each new server is a real VM start: **131 to 136 seconds**.

*[point at the chart]* At minute zero, the hybrid's forecast already asked for a second server, and it was serving by minute two. Reactive scaling only asked at minute three, and until its server was ready, wait times reached **3.1 seconds**, over our 2-second target.

Over the hour: **27** late requests with reactive scaling, **1** with the hybrid. That is **99.98** against **99.40** percent on time, for **2.6 percent** more cost.

### Slide 26: Demo · 18:00

*[switch to the dashboard: `python src/serving/demo.py`. It opens http://127.0.0.1:8050. Press "Play from minute 0".]*

This dashboard plays back our two real AWS runs: reactive on the left, our hybrid on the right, same traffic.

*[point at the top chart]* The top chart shows traffic in grey against the capacity that is actually serving, in green. The dashed line includes a GPU that is still booting.

*[point at the bottom chart]* The bottom chart shows how long users wait for the first word, against the 2-second line.

Watch minute three *[wait for it]*. Reactive sees the load rise and asks for a second GPU, but it takes over two minutes to boot. Until then, waits go above 3 seconds; the red shading marks those minutes. The hybrid saw it coming and had the GPU ready before the traffic arrived.

At the end: **27** late responses against **1**.

*[switch back to the slides]*

Joden will now give the key takeaway.

> **If the demo fails:** say "We also have the recording, here are the same results," and stay on slide 25. Its chart shows the same thing.

---

## PART F: JODEN

### Slide 27: Key takeaway · 18:40

If you remember one slide, remember this one.

*[point left]* A forecast that is right **on average** misses spikes, and spikes are exactly where autoscaling fails. On BurstGPT, the best-accuracy model gave the worst autoscaler.

*[point right]* The fix changes the **goal**, not the model: forecast the 90th percentile, and never go below reactive. In simulation, this improved reliability on every trace for a few percent more cost.

So: **judge a forecast by the decision it drives, not only by its error.**

### Slide 28: Limitations · 19:10

We want to be honest about the limits.

- The real GPU replays are one hour per policy, so the statistics still come from simulation.
- The simulator uses a fixed capacity per GPU; our capacity model is not inside it yet.
- The Azure test sets are short, and BurstGPT's test period is much quieter than its training period.
- The superlinear EMR speedup is explained by measurements, but not isolated by a controlled experiment.

Pushkal will conclude.

---

## PART G: PUSHKAL

### Slide 29: Conclusion · 19:35

To conclude:

- Spark DataFrames carry the whole pipeline over **54.7 million** requests, and scale **3.1 to 18.9 times** on EMR, with the bigger cluster also the cheaper one.
- TorchDistributor connects Spark to distributed PyTorch without losing accuracy.
- Our main finding: **forecast accuracy and autoscaling quality are not the same thing.** A 90th-percentile forecast combined with reactive scaling is never worse, and on real AWS GPUs it cut late requests from **27 to 1**.

Next, we want to put the capacity model inside the autoscaler and run longer cloud replays.

### Slide 30: Contributions · 20:00

Our contributions:

- I built the Spark pipeline and the EMR scaling study, the LSTMs and distributed training, the simulator and hybrid policy, and the GPU and AWS experiments.
- Joden reviewed the forecasting literature, chose the baselines, designed the features and the time split, ran the EMR accuracy run, and analysed the spike errors.

Everything is in the repository and the paper.

**[Both]** Thank you for listening. We are happy to take your questions.
