#!/bin/bash
# Baseline without autoscaling: the same 60-minute replay on ONE fixed vLLM replica (GPU 0).
# Waits for replay_all.sh to finish first. usage: nohup bash replay_fixed1.sh > logs/replay_fixed1.log 2>&1 &
cd $HOME/inferflow
until grep -q REPLAY_ALL_DONE logs/replay_all.log 2>/dev/null; do sleep 30; done
docker rm -f inferflow-vllm-g0 inferflow-vllm-g1 >/dev/null 2>&1; sleep 5
echo "=== fixed1 $(date -Is)"
.venv/bin/python src/serving/replay.py --policy reactive --dataset azure_code --start-b 28597646 --minutes 60 \
  --series data --backend proc --gpus 0 --base-port 8100 --max-replicas 1 \
  --proc-cmd "bash $HOME/inferflow/vllm_replica.sh {gpu} {port}" \
  --proc-stop-cmd "docker rm -f inferflow-vllm-g{gpu}" --proc-logdir logs/replay_fixed1 \
  --cap 193784 --peak-replicas 1.4 --headroom 1.2 --cooldown 5 --minute-s 60 --slo-ttft 2.0 \
  --served-model qwen3.5-9b --stop-at-end --tag r9700_vllm_fixed1 --out out/serving
docker rm -f inferflow-vllm-g0 inferflow-vllm-g1 >/dev/null 2>&1
echo FIXED1_DONE $(date -Is)
