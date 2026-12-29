#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
export ANNOTATION_HOST="${ANNOTATION_HOST:-127.0.0.1}"
export ANNOTATION_PORT="${ANNOTATION_PORT:-18088}"
export ANNOTATION_LEGACY_READONLY="${ANNOTATION_LEGACY_READONLY:-1}"
export ANNOTATION_EXPOSE_TRACEBACK="${ANNOTATION_EXPOSE_TRACEBACK:-0}"
export ANNOTATION_MAX_REQUEST_BODY_BYTES="${ANNOTATION_MAX_REQUEST_BODY_BYTES:-26214400}"
export VLM_API_BASE="${VLM_API_BASE:-http://127.0.0.1:18089/v1}"
export VLM_MODEL="${VLM_MODEL:-qwen2.5-vl}"

PYTHON_BIN="${PYTHON_BIN:-}"
if [[ -z "${PYTHON_BIN}" ]]; then
  if command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
  elif [[ -x /root/miniconda3/bin/python3.12 ]]; then
    PYTHON_BIN="/root/miniconda3/bin/python3.12"
  elif [[ -x /root/miniconda3/bin/python ]]; then
    PYTHON_BIN="/root/miniconda3/bin/python"
  else
    PYTHON_BIN="python3"
  fi
fi

if [[ -f annotation_server.pid ]]; then
  pid_value="$(cat annotation_server.pid)"
  if kill -0 "${pid_value}" 2>/dev/null; then
    pid_cmd="$(ps -p "${pid_value}" -o args= 2>/dev/null || true)"
    if [[ "${pid_cmd}" == *" server.py"* || "${pid_cmd}" == "server.py" ]]; then
      echo "annotation server already running pid ${pid_value}, port ${ANNOTATION_PORT}"
      exit 0
    fi
  fi
fi
existing_pid="$(ps -ef | awk '/[p]ython/ && $NF == "server.py" {print $2}' | head -1 || true)"
if [[ -n "${existing_pid}" ]]; then
  echo "${existing_pid}" > annotation_server.pid
  echo "annotation server already running pid ${existing_pid}, port ${ANNOTATION_PORT}"
  exit 0
fi

nohup "${PYTHON_BIN}" server.py > annotation_server.log 2>&1 &
echo $! > annotation_server.pid
echo "annotation server pid $(cat annotation_server.pid), port ${ANNOTATION_PORT}"
