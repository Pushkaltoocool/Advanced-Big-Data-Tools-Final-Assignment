#!/bin/bash
# LSTM training on CPU vs one R9700 GPU (ROCm PyTorch from the vLLM image): same code, data, seed and hyper-parameters.
# Waits for the replay runs (GPUs busy) to finish. usage: nohup bash lstm_hw.sh > logs/lstm_hw.log 2>&1 &
cd $HOME/inferflow
until grep -q FIXED1_DONE logs/replay_fixed1.log 2>/dev/null; do sleep 30; done
for d in run_cpu8 run_cpu16 run_gpu; do mkdir -p $d; ln -sfn $HOME/inferflow/data/series_res60 $d/series_res60; done
ARGS="--lookback 30 --epochs 30 --horizon 3"
for DS in azure_code burstgpt; do
  for Q in "" "--quantile 0.9"; do
    echo "=== $DS $Q cpu8 $(date -Is)";  .venv/bin/python src/lstm_forecast.py --out run_cpu8  --dataset $DS $ARGS $Q --threads 8  | tail -4
    echo "=== $DS $Q cpu16 $(date -Is)"; .venv/bin/python src/lstm_forecast.py --out run_cpu16 --dataset $DS $ARGS $Q --threads 16 | tail -4
    echo "=== $DS $Q gpu $(date -Is)"
    docker run --rm --device /dev/kfd --device /dev/dri --group-add video --security-opt seccomp=unconfined \
      -e ROCR_VISIBLE_DEVICES=0 -v $HOME/inferflow:/w -w /w --entrypoint /opt/vllm/bin/python3 tcclaviger/vllm:latest \
      src/lstm_forecast.py --out run_gpu --dataset $DS $ARGS $Q --threads 8 --device cuda | tail -4
  done
done
.venv/bin/python -c "import torch,platform; print('cpu torch', torch.__version__, platform.processor())"
lscpu | grep 'Model name'
echo LSTM_HW_DONE $(date -Is)
