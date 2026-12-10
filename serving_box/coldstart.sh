#!/usr/bin/env bash
# Cold-start timing: launch -> /health 200 -> first token, repeated.  coldstart.sh <engine> <gpu> <port> <reps> [drop]
# engine: vllm | llamacpp;  drop=1 drops the OS page cache first (weights read from NVMe; needs sudo -S on stdin)
ENGINE=$1; GPU=$2; PORT=$3; REPS=${4:-3}; DROP=${5:-0}; ROOT=$HOME/inferflow; OUT=$ROOT/out/coldstart_${ENGINE}.tsv
mkdir -p $ROOT/out $ROOT/logs; [ -f $OUT ] || echo -e "engine\tgpu\trep\tpage_cache\thealthy_s\tfirst_token_s" > $OUT
for r in $(seq 1 $REPS); do
  [ "$DROP" = 1 ] && { sync; echo "$SUDO_PW" | sudo -S -p "" sh -c "echo 3 > /proc/sys/vm/drop_caches" && echo "page cache dropped" >&2; }
  t0=$(date +%s.%N)
  if [ $ENGINE = vllm ]; then
    setsid bash $ROOT/vllm_replica.sh $GPU $PORT > $ROOT/logs/cs_${ENGINE}_g${GPU}_$r.log 2>&1 < /dev/null &
  else
    HIP_VISIBLE_DEVICES=$GPU setsid $HOME/.unsloth/llama.cpp/build/bin/llama-server -m $ROOT/models/Qwen3.5-9B-Q4_K_M.gguf \
      --host 127.0.0.1 --port $PORT -ngl 999 -np 16 -c 65536 --flash-attn on > $ROOT/logs/cs_${ENGINE}_g${GPU}_$r.log 2>&1 < /dev/null &
  fi
  PID=$!
  until curl -sf localhost:$PORT/health >/dev/null; do sleep 0.2; kill -0 $PID 2>/dev/null || { echo "server died"; tail -20 $ROOT/logs/cs_${ENGINE}_g${GPU}_$r.log; exit 1; }; done
  t1=$(date +%s.%N)
  curl -s localhost:$PORT/v1/completions -H "Content-Type: application/json" \
    -d '{"model":"qwen3.5-9b","prompt":"Hello","max_tokens":1,"temperature":0}' > /dev/null
  t2=$(date +%s.%N)
  row="$ENGINE\t$GPU\t$r\t$([ "$DROP" = 1 ] && echo cold || echo warm)\t$(python3 -c "print(round($t1-$t0,2))")\t$(python3 -c "print(round($t2-$t0,2))")"
  echo -e "$row" | tee -a $OUT
  if [ $ENGINE = vllm ]; then docker rm -f inferflow-vllm-g$GPU >/dev/null; else pkill -x llama-server; fi
  sleep 5
done
