#!/usr/bin/env bash
# Research-gap experiments on one AWS L4 (g6.2xlarge, vLLM FP8), run from the repo root on the instance:
#   sudo bash aws/gpu/gap_bench.sh [sweep] [grid]
# sweep: LSTM mean + quantile models q = 0.5 ... 0.99 for all three traces, same settings as the paper
#        (lookback 30, 30 epochs, h = 3), trained on the GPU -> out/quantile_sweep/
# grid:  capacity at the SLO for a grid of prompt (prefill) and output (decode) lengths, to fit a
#        prefill/decode cost model -> out/aws_gpu/grid/profile_grid-in<I>-out<O>.json
# Expects src/ and out/local/series_res60/ (the series used for the paper's simulations).
set -uo pipefail
PY=/opt/vllm/bin/python; WHAT=${*:-sweep grid}

if [[ " $WHAT " == *" sweep "* ]]; then
  echo "=== quantile sweep $(date -Is)"
  VIRTUAL_ENV=/opt/vllm uv pip install -q pandas pyarrow
  systemctl stop vllm; sleep 5                      # the GPU to itself while training
  OUT=out/quantile_sweep; mkdir -p $OUT; ln -sfn ../local/series_res60 $OUT/series_res60
  for ds in azure_code azure_conv burstgpt; do
    for q in mean 0.5 0.7 0.8 0.9 0.95 0.99; do
      Q=""; [ $q = mean ] || Q="--quantile $q"
      echo "--- $ds $q"
      $PY src/lstm_forecast.py --out $OUT --dataset $ds $Q --lookback 30 --epochs 30 --horizon 3 --threads 8 --device cuda \
        | grep -E '"(mae|rmse|coverage|train_s)"'
    done
  done
  rm -f $OUT/series_res60
  systemctl start vllm
  until curl -sf localhost:8000/health >/dev/null; do sleep 2; done
fi

if [[ " $WHAT " == *" grid "* ]]; then
  echo "=== capacity grid $(date -Is)"
  HW="$(nvidia-smi --query-gpu=name --format=csv,noheader), vLLM $($PY -c 'import vllm;print(vllm.__version__)'), Qwen3.5-9B FP8"
  for IN in 128 512 2048 4096; do
    for OUTT in 16 128 512; do
      D=40; [ $OUTT = 512 ] && D=75                  # long outputs need a longer window to complete requests
      $PY src/serving/loadgen.py --url http://127.0.0.1:8000 --model qwen3.5-9b --label grid-in$IN-out$OUTT --hw "$HW" \
        --conc 1 2 4 8 16 32 64 --duration $D --in-tok $IN --out-tok $OUTT --out out/aws_gpu/grid 2>&1 | grep -E "capacity|SLO"
    done
  done
fi
echo GAP_BENCH_DONE
