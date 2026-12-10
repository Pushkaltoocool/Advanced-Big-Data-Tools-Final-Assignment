#!/bin/bash
# Closed-loop replay on the two R9700s with real vLLM replicas: reactive, hybrid, lstm (60 trace minutes each, real time).
# usage: nohup bash serving_box/replay_all.sh > logs/replay_all.log 2>&1 &
cd $HOME/inferflow
POLICIES=${POLICIES:-"reactive hybrid lstm"}
for P in $POLICIES; do
  docker rm -f inferflow-vllm-g0 inferflow-vllm-g1 >/dev/null 2>&1
  sleep 5
  echo "=== $P $(date -Is)"
  .venv/bin/python src/serving/replay.py --policy $P --dataset azure_code --start-b 28597646 --minutes 60 \
    --series data --model out/local/model_azure_code_lstm_q90_h3.pt \
    --backend proc --gpus 0,1 --base-port 8100 --max-replicas 2 \
    --proc-cmd "bash $HOME/inferflow/vllm_replica.sh {gpu} {port}" \
    --proc-stop-cmd "docker rm -f inferflow-vllm-g{gpu}" --proc-logdir logs/replay_$P \
    --cap 193784 --peak-replicas 1.4 --headroom 1.2 --cooldown 5 --minute-s 60 --slo-ttft 2.0 \
    --served-model qwen3.5-9b --stop-at-end --tag r9700_vllm_$P --out out/serving
done
docker rm -f inferflow-vllm-g0 inferflow-vllm-g1 >/dev/null 2>&1
echo REPLAY_ALL_DONE $(date -Is)
