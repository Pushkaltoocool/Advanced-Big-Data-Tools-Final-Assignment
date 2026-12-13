# InferFlow, Explained Simply

*A guide for someone who has never heard of Spark, GPUs or machine learning. Read it in about 15 minutes. The technical words are explained when they first appear and collected in the glossary at the end.*

---

## 1. The story in one paragraph

Chatbots like ChatGPT run on expensive computer chips called **GPUs**. The number of people using a chatbot changes all the time, sometimes suddenly. If the company runs too few GPUs, users wait. If it runs too many, it wastes money. Adding a GPU takes a couple of minutes, so by the time you notice a rush, it is too late to react. Our project, **InferFlow**, studies 54.7 million real chatbot requests to **predict** rushes a few minutes ahead, so that GPUs can be switched on before they are needed. Our surprising discovery: the prediction that is most accurate on average is **not** the one that works best. A prediction that deliberately aims high works better.

---

## 2. An everyday analogy: the coffee shop

Imagine you manage a busy coffee shop.

- **Customers** are chatbot requests.
- **Baristas** are GPUs. Each barista can make a certain number of drinks per minute.
- **Calling in an extra barista** takes 3 minutes: they have to come from the back room, wash their hands and set up. This is the **cold start**.
- **Your goal**: no customer waits more than 2 minutes. This is the **service-level objective (SLO)**.

**Strategy 1, react.** When the queue gets long, call another barista. The problem: they arrive 3 minutes later, and the rush has already caused a long queue. This is **reactive scaling**, and it is what most systems do.

**Strategy 2, predict the average.** Look at past days and predict how many customers come in the next 3 minutes. The problem: if you predict the *average*, you are too low about half the time, and most painfully at the *rushes*. Being one barista short builds a queue that lasts. Being one barista extra only costs a bit of wages.

**Strategy 3, ours: predict high and never go below react.** Instead of the average, predict a busy-but-realistic number: a level that is exceeded only 1 time in 10 (the **90th percentile**). Then staff whichever is *more*: what the queue needs right now, or what the high prediction says. You can never have fewer baristas than Strategy 1, so you can never do worse than it. But you often call people in *before* the rush.

That is the whole idea of the project. Everything else is how we built it, tested it, and showed it works at big-data scale.

---

## 3. Why chatbots are special

**"Tokens", not "requests".** A chatbot reads and writes text in small pieces called **tokens**, roughly three-quarters of a word each. Asking "What is 2+2?" is a few tokens. Asking for a 2,000-word essay is thousands of tokens. Both count as *one request*, but the essay is far more work. So we measure load in **tokens per minute**, not requests per minute.

**Slow to start.** A GPU server has to load the AI model (gigabytes of numbers) into memory before it can answer anything. On our own GPU this took **69 seconds**. On Amazon's cloud, starting a new machine took **131 to 147 seconds**. Once, the cloud had **no** spare machines at all.

---

## 4. What we actually did, step by step

### Step 1: Get a lot of real data
We used two public datasets of real chatbot traffic:

- **BurstGPT**, from a real chatbot service.
- **Azure LLM Inference traces**, from Microsoft's cloud: one week of code assistance and one week of conversation.

Together they hold **54.7 million requests**. That is too big to handle comfortably on one computer, which is why we used big-data tools.

### Step 2: Clean and summarise it with Spark
**Apache Spark** is a tool that splits a big job across many computers (**workers**) so they work at the same time. We used it to:

1. **Clean** the data and put both datasets into the same format.
2. **Count** the tokens in every minute, giving 194,400 one-minute totals.
3. **Build clues** (called **features**) for prediction: the load 1, 2, 5 and 10 minutes ago, recent averages, the time of day, and the load at the same time yesterday.

We ran this on **Amazon EMR**, which is Spark rented on Amazon's cloud, with 1 to 6 worker machines.

### Step 3: Train prediction models
We tried several ways of predicting the load 3 minutes ahead:

| Model | Plain-language description |
|---|---|
| Persistence | "The next minutes will look like now." (What reacting assumes.) |
| Seasonal naive | "Same as this time yesterday." |
| Linear regression | A weighted sum of the clues. |
| Random forest | Many simple decision trees vote. |
| Gradient-boosted trees | Trees built one after another, each fixing the last one's mistakes. |
| LSTM | A neural network that reads the last 30 minutes as a sequence. |

The first two are simple baselines. The middle three come from **Spark MLlib**, Spark's built-in machine-learning library. The LSTM uses **PyTorch**, and we trained it on several processes at once (**distributed training**).

**Fair testing.** We trained on the first 70% of the time period and tested on the last 15%, so a model never sees the "future" it is tested on.

### Step 4: Find the surprise
We measured accuracy with **mean absolute error (MAE)**: on average, how far off is the prediction? Then we used each model to drive an autoscaler in a **simulator**, a program that pretends to run GPUs and tracks the queue minute by minute.

**Result:** the model with the *best* accuracy (the random forest) produced the *worst* autoscaler. It met the target in only 93.9% of minutes, while simply reacting got 97.7%. Every average-predicting model was worse than reacting.

**Why:** average predictions are low at exactly the moments that matter, the spikes. The average-trained LSTM under-predicted **70%** of spike minutes.

### Step 5: Fix it

- We retrained the same LSTM to predict the **90th percentile** instead of the average. The training rule that does this is called the **pinball loss**, and it punishes predicting too low 9 times more than predicting too high.
- We combined it with reacting: **run the larger of the two** (the **hybrid policy**).

**Result in simulation:** the hybrid beat reacting on all three datasets, by 0.47 to 2.16 percentage points, for only 1.6 to 4.8% more GPU time. It was never worse in any of 248 one-hour test windows.

### Step 6: Test on real GPUs
Simulation makes assumptions, so we rented **three real NVIDIA L4 GPU machines** on Amazon and replayed one real hour of traffic (4,536 requests) through a real AI model (Qwen3.5-9B served with **vLLM**, a fast serving program).

- **Reacting:** 27 requests were late (99.40% on time).
- **Hybrid:** 1 request was late (99.98% on time), for 2.6% more cost.

You can watch this happen in our dashboard demo.

### Step 7: Measure how well Spark scales
The course asks: does adding computers make the job faster, and is it worth it? We ran the full 54.7 million requests on 1, 3, 4, 5 and 6 workers and measured five things:

| Metric | Meaning | Our result (per-request task, 1 → 6 workers) |
|---|---|---|
| Execution time | How long the job takes | 15,510 s (4.3 h) → 819 s (14 min) |
| Throughput | Records processed per second | 3.5 k → 66.9 k per second |
| Speedup | How many times faster than 1 worker | 18.95× |
| Efficiency | Speedup per worker (1.0 = perfect) | 3.16 |
| Cost | AWS bill for one run | $2.45 → $0.45 |

**Why is it more than 6 times faster with 6 workers?** With only one worker, the data did not fit in memory. The computer kept writing data to disk and cleaning up memory (**garbage collection**), wasting a quarter of its time. With more workers, everything fit in memory. So the one-worker run was unusually slow, not the six-worker run unusually fast.

**Why is the bigger cluster cheaper?** You pay per machine per hour. Six workers cost more per hour but finish 19 times sooner, so the total bill is lower.

---

## 5. The three things to remember

1. **Prediction accuracy is not the same as good decisions.** When mistakes in one direction hurt more, aim to be safe, not to be average.
2. **The hybrid is safe by design.** It never runs fewer GPUs than reacting, so it can only help.
3. **Big-data tools made it possible and affordable.** Spark processed 54.7 million requests up to 19 times faster on six workers, and the bigger cluster even cost less.

---

## 6. Glossary

| Term | Meaning |
|---|---|
| **All-reduce** | Processes share and average their results with each other; used in distributed training. |
| **Autoscaling** | Automatically adding or removing servers as load changes. |
| **AWS** | Amazon Web Services, Amazon's cloud where you rent computers by the hour. |
| **Cold start** | The time a new server needs before it can do useful work. |
| **DataFrame** | A table of data that Spark spreads across workers. |
| **DDP** | Distributed Data Parallel, PyTorch's way of training one model on several processes at once. |
| **EC2** | AWS's service for renting individual virtual machines. |
| **EMR** | Elastic MapReduce, AWS's service for running Spark clusters. |
| **ETL** | Extract, Transform, Load: reading, cleaning and storing data. |
| **Feature** | A clue a model uses to make a prediction. |
| **Garbage collection (GC)** | The computer cleaning up unused memory; too much means memory is tight. |
| **GPU** | Graphics Processing Unit, the chip that runs AI models fast. |
| **Hybrid policy** | Our rule: run the larger of (what reacting wants, what the 90th-percentile forecast wants). |
| **LLM** | Large Language Model, the AI behind chatbots. |
| **LSTM** | Long Short-Term Memory, a neural network for sequences such as time series. |
| **MAE** | Mean Absolute Error, the average size of prediction mistakes. |
| **MLlib** | Spark's machine-learning library. |
| **Parquet** | An efficient file format for big tables. |
| **Percentile / quantile** | The 90th percentile is the value that 90% of cases fall below. |
| **Persistence** | Predicting that the future equals the present. |
| **Pinball loss** | A training rule that makes a model predict a chosen percentile instead of the average. |
| **Reactive scaling** | Adding servers only after load has gone up. |
| **Replica** | One copy of the AI server running on one GPU. |
| **S3** | Amazon's cloud file storage. |
| **Shuffle** | Spark moving data between workers, e.g. to group it. |
| **SLO** | Service-Level Objective, the promise to users, e.g. "first word within 2 seconds". |
| **Spark** | A tool that splits big data jobs across many computers. |
| **Spill** | Spark writing data to disk because memory is full; it slows things down. |
| **Token** | A small piece of text, about three-quarters of a word. |
| **TorchDistributor** | A tool that launches PyTorch training from Spark. |
| **TTFT** | Time To First Token, how long until the user sees the first word of the answer. |
| **vLLM** | A fast program for serving LLMs on GPUs. |
| **Worker** | One computer in a Spark cluster that does part of the work. |
