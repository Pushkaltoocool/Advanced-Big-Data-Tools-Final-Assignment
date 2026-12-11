#!/usr/bin/env bash
# On-instance benchmark for an AWS GPU replica, with the same settings as the R9700 runs:
#   1. load-generator profile of the running vLLM server (512 in / 128 out, 45 s per level, concurrency 1-64)
#   2. process cold start: restart vllm.service -> /health -> first token, 3 times (weights in page cache)
#   3. LSTM training on GPU (cuDNN and native kernels) and CPU (8 threads), both datasets, h = 3
# Usage (from the repo root on the instance): sudo bash aws/gpu/bench.sh <label>
# Expects src/ and out/series_box (the series used on the R9700) next to it. Results go to out/aws_gpu/.
set -uo pipefail
LABEL=${1:-g6.2xlarge-L4-vllm-fp8}; PY=/opt/vllm/bin/python; OUT=out/aws_gpu; mkdir -p $OUT/lstm
HW="$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader), $(nproc) vCPU $(lscpu | sed -n 's/^Model name: *//p'), vLLM $($PY -c 'import vllm;print(vllm.__version__)'), Qwen3.5-9B FP8"
echo "hw: $HW"

echo "=== profile $(date -Is)"
$PY src/serving/loadgen.py --url http://127.0.0.1:8000 --model qwen3.5-9b --label $LABEL --hw "$HW" \
  --conc 1 2 4 8 16 32 64 --duration 45 --in-tok 512 --out-tok 128 --out $OUT

echo "=== process cold start $(date -Is)"
echo -e "rep\thealthy_s\tfirst_token_s" > $OUT/coldstart_process.tsv
for r in 1 2 3; do
  systemctl stop vllm; sleep 5
  t0=$(date +%s.%N); systemctl start --no-block vllm
  until curl -sf localhost:8000/health >/dev/null; do sleep 0.2; done; t1=$(date +%s.%N)
  curl -s localhost:8000/v1/completions -H "Content-Type: application/json" \
    -d '{"model":"qwen3.5-9b","prompt":"Hello","max_tokens":1,"temperature":0}' >/dev/null; t2=$(date +%s.%N)
  echo -e "$r\t$(python3 -c "print(round($t1-$t0,2))")\t$(python3 -c "print(round($t2-$t0,2))")" | tee -a $OUT/coldstart_process.tsv
done
journalctl -u vllm -b --no-pager | grep -iE 'Loading weights took|Model loading took|compil.*took|Graph capturing finished|init engine' | tail -8 > $OUT/vllm_phases.txt

echo "=== LSTM $(date -Is)"
VIRTUAL_ENV=/opt/vllm uv pip install -q pandas pyarrow
systemctl stop vllm; sleep 5          # free the GPU for training
ln -sfn ../../series_box $OUT/lstm/series_res60 2>/dev/null || true
mkdir -p $OUT/lstm_cpu $OUT/lstm_native; ln -sfn ../../series_box $OUT/lstm_cpu/series_res60; ln -sfn ../../series_box $OUT/lstm_native/series_res60
A="--lookback 30 --epochs 30 --horizon 3 --threads 8"
for ds in azure_code burstgpt; do
  echo "--- $ds gpu cudnn";  $PY src/lstm_forecast.py --out $OUT/lstm        --dataset $ds $A --device cuda              | grep -E '"(mae|train_s)"'
  echo "--- $ds gpu native"; $PY src/lstm_forecast.py --out $OUT/lstm_native --dataset $ds $A --device cuda --no-cudnn  | grep -E '"(mae|train_s)"'
  echo "--- $ds cpu8";       $PY src/lstm_forecast.py --out $OUT/lstm_cpu    --dataset $ds $A --device cpu               | grep -E '"(mae|train_s)"'
done
systemctl start vllm
echo BENCH_DONE
