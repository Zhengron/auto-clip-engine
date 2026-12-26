#!/usr/bin/env bash
set -euo pipefail

ROOT=/mnt/d/Codex/tiktok-agency-ai-enablement/delivery_programs/auto_clip
PYTHON=/home/administrator/Qwen3-TTS/venv/bin/python
DEMO=/home/administrator/Qwen3-TTS/venv/bin/qwen-tts-demo
MODEL=/home/administrator/Qwen3-TTS/models/Qwen/Qwen3-TTS-12Hz-1.7B-Base
LOG="$ROOT/temp/qwen_tts_demo.log"
PID_FILE="$ROOT/temp/qwen_tts_demo.pid"

mkdir -p "$ROOT/temp"
if [[ -s "$PID_FILE" ]]; then
  existing_pid="$(tr -dc '0-9' < "$PID_FILE")"
  if [[ -n "$existing_pid" ]] && kill -0 "$existing_pid" 2>/dev/null; then
    echo "Qwen-TTS is already running with PID $existing_pid"
    exit 0
  fi
fi

nohup "$DEMO" "$MODEL" \
  --device cuda:0 \
  --dtype bfloat16 \
  --no-flash-attn \
  --ip 0.0.0.0 \
  --port 8000 \
  --concurrency 1 \
  >"$LOG" 2>&1 </dev/null &

pid=$!
printf '%s\n' "$pid" > "$PID_FILE"
echo "Started Qwen-TTS with PID $pid"
