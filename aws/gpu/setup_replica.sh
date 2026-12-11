#!/bin/bash
# EC2 user-data for an InferFlow GPU replica (Deep Learning Base OSS Nvidia Driver AMI, Ubuntu 24.04).
# Installs vLLM, downloads Qwen3.5-9B (BF16 weights, quantised to FP8 at load) and the Q4_K_M GGUF +
# llama.cpp CUDA build (same engine/quantisation as the laptop runs), and registers vllm.service so a
# replica serves on :8000 as soon as it boots. Boot milestones go to /var/log/inferflow-boot.log.
set -euxo pipefail
exec > /var/log/inferflow-setup.log 2>&1
echo "setup-start $(date +%s.%N)"
export HOME=/root
MODEL=Qwen/Qwen3.5-9B
QUANT=${QUANT:-fp8}

curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
uv venv /opt/vllm --python 3.12
VIRTUAL_ENV=/opt/vllm uv pip install vllm "huggingface_hub[hf_xet]"
/opt/vllm/bin/hf download $MODEL --local-dir /opt/models/Qwen3.5-9B
/opt/vllm/bin/hf download unsloth/Qwen3.5-9B-GGUF Qwen3.5-9B-Q4_K_M.gguf --local-dir /opt/models
mkdir -p /opt/llama
curl -sL https://github.com/ggml-org/llama.cpp/releases/download/b13132/llama-b13132-bin-ubuntu-cuda-12.8-x64.tar.gz \
  | tar xz -C /opt/llama --strip-components=1 || echo "llama.cpp download failed (optional)"

cat > /etc/systemd/system/vllm.service <<EOF
[Unit]
Description=vLLM Qwen3.5-9B
After=network-online.target
Wants=network-online.target
[Service]
Environment=HOME=/root
Environment=HF_HUB_OFFLINE=1
ExecStartPre=/bin/sh -c 'echo "vllm-exec \$(date +%%s.%%N) uptime \$(cut -d" " -f1 /proc/uptime)" >> /var/log/inferflow-boot.log'
ExecStart=/opt/vllm/bin/vllm serve /opt/models/Qwen3.5-9B --served-model-name qwen3.5-9b --host 0.0.0.0 --port 8000 \
  --max-model-len 8192 --gpu-memory-utilization 0.90 --quantization $QUANT \
  --limit-mm-per-prompt '{"image":0,"video":0}'
ExecStartPost=/bin/sh -c 'until curl -sf localhost:8000/health; do sleep 0.5; done; echo "vllm-healthy \$(date +%%s.%%N) uptime \$(cut -d" " -f1 /proc/uptime)" >> /var/log/inferflow-boot.log'
TimeoutStartSec=1800
Restart=on-failure
[Install]
WantedBy=multi-user.target
EOF
# hard runtime cap on EVERY boot (also after stop/start): shut down after RUN_CAP_MIN minutes
# (on-demand instances launched by gpu.sh terminate on shutdown; persistent spot ones stop)
echo "@reboot root /sbin/shutdown -h +${RUN_CAP_MIN:-300}" > /etc/cron.d/inferflow-runcap
/sbin/shutdown -h +${RUN_CAP_MIN:-300}
systemctl daemon-reload
systemctl enable vllm.service
systemctl start vllm.service
echo "setup-done $(date +%s.%N)"
