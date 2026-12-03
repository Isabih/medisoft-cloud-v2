#!/usr/bin/env bash
# One-time optional Ollama installation on the Medisoft cloud host.
set -euo pipefail
if [[ $(id -u) -eq 0 ]]; then echo "Run as the normal medisoft user, not root."; exit 1; fi
if [[ "${1:-}" != "--accept-model-license" ]]; then
  echo "Review https://ollama.com/library/qwen2.5:3b and its research license."
  echo "Run with --accept-model-license only if your intended use is permitted."
  exit 1
fi
avail=$(awk '/MemAvailable:/ {print $2}' /proc/meminfo)
if (( avail < 4194304 )); then
  echo "Less than 4 GiB available RAM. Refusing installation on this replication host."
  echo "Use a separate AI host or increase available memory; do not bypass this check."
  exit 1
fi
if (( $(df -Pk /var | awk 'NR==2 {print $4}') < 5242880 )); then
  echo "At least 5 GiB available disk required."; exit 1
fi
if ! command -v ollama >/dev/null; then
  tmp=$(mktemp)
  trap 'rm -f "$tmp"' EXIT
  curl --fail --silent --show-error --location https://ollama.com/install.sh -o "$tmp"
  sh "$tmp"
fi
sudo install -d -m 755 /etc/systemd/system/ollama.service.d
sudo tee /etc/systemd/system/ollama.service.d/medisoft-limits.conf >/dev/null <<'EOF'
[Service]
Environment="OLLAMA_HOST=127.0.0.1:11434"
Environment="OLLAMA_NO_CLOUD=1"
Environment="OLLAMA_NUM_PARALLEL=1"
Environment="OLLAMA_MAX_LOADED_MODELS=1"
Environment="OLLAMA_MAX_QUEUE=2"
Environment="OLLAMA_KEEP_ALIVE=0"
CPUQuota=100%
MemoryHigh=3G
MemoryMax=4G
Nice=15
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now ollama
sudo systemctl restart ollama
for i in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:11434/api/version >/dev/null; then break; fi
  sleep 1
done
curl -fsS http://127.0.0.1:11434/api/version
OLLAMA_HOST=127.0.0.1:11434 ollama pull qwen2.5:3b
OLLAMA_HOST=127.0.0.1:11434 ollama list
echo "Installation complete. Enable ENABLE_LOCAL_AI=true in backend/.env only after verifying resource headroom."
