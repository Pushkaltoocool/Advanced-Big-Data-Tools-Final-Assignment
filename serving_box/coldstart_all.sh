#!/usr/bin/env bash
# All cold-start measurements, sequential (page-cache drops affect the whole host).
# The sudo password is read from ~/inferflow/.pw (mode 600), which is deleted immediately.
ROOT=$HOME/inferflow; cd $ROOT
PW=$(cat $ROOT/.pw 2>/dev/null); rm -f $ROOT/.pw; export SUDO_PW="$PW"
docker rm -f inferflow-vllm-g0 inferflow-vllm-g1 >/dev/null 2>&1; pkill -x llama-server; sleep 5; ! curl -sf localhost:8100/health >/dev/null && ! curl -sf localhost:8101/health >/dev/null || { echo "ports still busy"; exit 1; }
echo "$PW" | sudo -S -p "" true
rm -f out/coldstart_*.tsv
bash coldstart.sh llamacpp 0 8100 3 0
bash coldstart.sh vllm 1 8101 3 0
echo "$PW" | sudo -S -p "" true; bash coldstart.sh llamacpp 0 8100 2 1
echo "$PW" | sudo -S -p "" true; bash coldstart.sh vllm 1 8101 2 1
echo ALL_DONE
