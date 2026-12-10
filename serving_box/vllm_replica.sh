#!/usr/bin/env bash
# One vLLM replica of Qwen3.5-9B (BF16) pinned to one AMD R9700 (ROCm), in the foreground.
#   bash vllm_replica.sh <gpu> <port>        stop: docker rm -f inferflow-vllm-g<gpu>
# Compile caches persist under ~/inferflow/cache, as they would on a production node image.
GPU=$1; PORT=$2; NAME=inferflow-vllm-g$GPU; ROOT=$HOME/inferflow
docker rm -f $NAME >/dev/null 2>&1 || true
exec docker run --rm --name $NAME --network host --ipc host --shm-size 16g \
  --device /dev/kfd --device /dev/dri --group-add video --security-opt seccomp=unconfined \
  -v $ROOT/models/Qwen3.5-9B:/app/models:ro -v $ROOT/cache:/cache \
  -e TRITON_CACHE_DIR=/cache/triton -e VLLM_CACHE_ROOT=/cache/vllm -e TORCHINDUCTOR_CACHE_DIR=/cache/inductor \
  -e VLLM_ROCM_USE_AITER=0 -e ROCR_VISIBLE_DEVICES=$GPU -e OMP_NUM_THREADS=8 \
  tcclaviger/vllm:latest /app/models \
  --served-model-name qwen3.5-9b --host 127.0.0.1 --port $PORT \
  --max-model-len 8192 --gpu-memory-utilization 0.90 --max-num-seqs 128 --enable-prefix-caching \
  --limit-mm-per-prompt '{"image":0,"video":0}'
