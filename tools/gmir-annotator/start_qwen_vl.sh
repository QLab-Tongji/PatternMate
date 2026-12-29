#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
export QWEN_VL_MODEL_PATH="${QWEN_VL_MODEL_PATH:-/root/models/Qwen2.5-VL-7B-Instruct}"
export QWEN_VL_HOST="${QWEN_VL_HOST:-127.0.0.1}"
export QWEN_VL_PORT="${QWEN_VL_PORT:-18089}"
export QWEN_VL_MAX_NEW_TOKENS="${QWEN_VL_MAX_NEW_TOKENS:-4096}"
export QWEN_VL_MAX_PIXELS="${QWEN_VL_MAX_PIXELS:-602112}"
PYTHON_BIN="${PYTHON_BIN:-/root/miniconda3/bin/python3.12}"

if [[ -f qwen_vl_server.pid ]] && kill -0 "$(cat qwen_vl_server.pid)" 2>/dev/null; then
  echo "qwen vl server already running pid $(cat qwen_vl_server.pid), port ${QWEN_VL_PORT}"
  exit 0
fi
existing_pid="$(ps -ef | awk '/[p]ython.*qwen_vl_server.py/{print $2}' | head -1 || true)"
if [[ -n "${existing_pid}" ]]; then
  echo "${existing_pid}" > qwen_vl_server.pid
  echo "qwen vl server already running pid ${existing_pid}, port ${QWEN_VL_PORT}"
  exit 0
fi

nohup "${PYTHON_BIN}" qwen_vl_server.py > qwen_vl_server.log 2>&1 &
echo $! > qwen_vl_server.pid
echo "qwen vl server pid $(cat qwen_vl_server.pid), port ${QWEN_VL_PORT}"
