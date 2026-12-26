#!/usr/bin/env bash
set -euo pipefail

ROOT=/mnt/d/Codex/tiktok-agency-ai-enablement/delivery_programs/auto_clip
PYTHON=/home/administrator/Qwen3-TTS/venv/bin/python
PROXY="$ROOT/qwen_tts_gradio_proxy.py"
REF_ROOT=/mnt/d/Codex/tiktok-agency-ai-enablement/source_assets/material/derived_qwen_voice_refs

start_proxy() {
  local template_id="$1"
  local port="$2"
  local ref_audio="$3"
  local pid_file="$ROOT/temp/qwen_${template_id}_proxy.pid"
  local log_file="$ROOT/temp/qwen_${template_id}_proxy.log"
  local running_pid
  running_pid="$(pgrep -f "$PROXY.*--port $port" | head -n 1 || true)"
  if [[ -n "$running_pid" ]]; then
    printf '%s\n' "$running_pid" > "$pid_file"
    echo "$template_id proxy is already running with PID $running_pid"
    return
  fi
  if [[ -s "$pid_file" ]]; then
    local existing_pid
    existing_pid="$(tr -dc '0-9' < "$pid_file")"
    if [[ -n "$existing_pid" ]] && kill -0 "$existing_pid" 2>/dev/null; then
      echo "$template_id proxy is already running with PID $existing_pid"
      return
    fi
  fi
  setsid -f "$PYTHON" "$PROXY" \
    --gradio-url http://127.0.0.1:8000 \
    --ref-audio "$ref_audio" \
    --x-vector-only \
    --host 0.0.0.0 \
    --port "$port" \
    >"$log_file" 2>&1 </dev/null
  sleep 1
  local pid
  pid="$(pgrep -f "$PROXY.*--port $port" | head -n 1 || true)"
  if [[ -z "$pid" ]]; then
    echo "Failed to start $template_id proxy; inspect $log_file" >&2
    exit 1
  fi
  printf '%s\n' "$pid" > "$pid_file"
  echo "Started $template_id proxy with PID $pid on port $port"
}

start_proxy st05 9885 "$REF_ROOT/st05_sample_voice_ref.wav"
