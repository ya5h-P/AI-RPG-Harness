#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
LLM_PORT="${LLM_PORT:-8080}"
APP_HOST="${HOST:-127.0.0.1}"
APP_PORT="${PORT:-7860}"
PID_FILE="$ROOT/.server.pid"

usage() {
  cat <<EOF
Usage: ./start.sh [command|options]

Commands:
  (default)        Start Web UI in foreground
  --tailscale      Also bind Tailscale IP so you can play from your phone
  --bg             Start in background (writes data/logs/server.log + .server.pid)
  status           Check LLM server and Web UI health + print URLs
  stop             Stop background Web UI server
  test             Run the unit test suite
  -h, --help       Show this help message

Options:
  Combine --bg with --tailscale (e.g. ./start.sh --bg --tailscale).
  Non-loopback binds require APP_AUTH_TOKEN or --allow-unauthenticated.
  Env vars: PORT (7860), HOST (127.0.0.1), LLM_URL (http://127.0.0.1:8080),
            LLM_PORT (8080), APP_AUTH_TOKEN, ALLOWED_HOSTS,
            ALLOW_UNAUTHENTICATED_NON_LOOPBACK
EOF
}

cmd_status() {
  local llm_base="${LLM_URL:-http://127.0.0.1:${LLM_PORT}}"
  if curl -sf "${llm_base%/}/health" >/dev/null 2>&1 || curl -sf "${llm_base%/}/v1/models" >/dev/null 2>&1; then
    echo "LLM server   : RUNNING (${llm_base})"
  else
    echo "LLM server   : STOPPED (expected at ${llm_base})"
  fi
  local probe_host="$APP_HOST"
  if [[ "$probe_host" == "0.0.0.0" || "$probe_host" == "::" ]]; then
    probe_host="127.0.0.1"
  fi
  local curl_auth=()
  if [[ -n "${APP_AUTH_TOKEN:-}" ]]; then
    curl_auth=(-H "Authorization: Bearer ${APP_AUTH_TOKEN}")
  fi
  if curl -sf "${curl_auth[@]}" "http://${probe_host}:${APP_PORT}/api/llm/status" >/dev/null 2>&1; then
    echo "Web UI       : RUNNING (http://${probe_host}:${APP_PORT})"
    if command -v tailscale >/dev/null 2>&1; then
      ts_ip=$(tailscale ip -4 2>/dev/null | head -n1 || true)
      if [[ -n "$ts_ip" ]]; then
        echo "Phone/TS URL : http://${ts_ip}:${APP_PORT}"
      fi
    fi
  else
    echo "Web UI       : STOPPED (port ${APP_PORT})"
  fi
}

_wait_for_pids_exit() {
  local pids=("$@")
  local deadline=$((SECONDS + 5))
  while (( SECONDS < deadline )); do
    local alive=0
    for p in "${pids[@]}"; do
      if [[ -n "$p" ]] && kill -0 "$p" 2>/dev/null; then
        alive=1
        break
      fi
    done
    if [[ "$alive" -eq 0 ]]; then
      return 0
    fi
    sleep 0.1
  done
  for p in "${pids[@]}"; do
    if [[ -n "$p" ]] && kill -0 "$p" 2>/dev/null; then
      kill -9 "$p" 2>/dev/null || true
    fi
  done
}

cmd_stop() {
  local stopped=0
  local pids_to_wait=()
  if [[ -f "$PID_FILE" ]]; then
    pid="$(cat "$PID_FILE")"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      pids_to_wait+=("$pid")
      echo "Stopped Web UI (PID $pid)"
      stopped=1
    fi
    rm -f "$PID_FILE"
  fi
  local extra_pids
  extra_pids="$(ps -eo pid,args | awk -v p="$ROOT/server.py" '$2 ~ /python/ { for (i=3; i<=NF; i++) if ($i == p) { print $1; break } }')"
  if [[ -n "$extra_pids" ]]; then
    for ep in $extra_pids; do
      kill "$ep" 2>/dev/null || true
      pids_to_wait+=("$ep")
    done
    echo "Stopped Web UI"
    stopped=1
  fi
  if (( ${#pids_to_wait[@]} > 0 )); then
    _wait_for_pids_exit "${pids_to_wait[@]}"
  fi
  if [[ "$stopped" -eq 0 ]]; then
    echo "No background Web UI running"
  fi
}

BG_MODE=0
SERVER_ARGS=()
for arg in "$@"; do
  case "$arg" in
    -h|--help|help)
      usage
      exit 0
      ;;
    status)
      cmd_status
      exit 0
      ;;
    stop)
      cmd_stop
      exit 0
      ;;
    test)
      cd "$ROOT"
      exec python3 -m unittest -v test_harness.py
      ;;
    --bg)
      BG_MODE=1
      ;;
    *)
      SERVER_ARGS+=("$arg")
      ;;
  esac
done

mkdir -p "$ROOT/data/logs"

if [[ "$BG_MODE" -eq 1 ]]; then
  cmd_stop >/dev/null 2>&1 || true
  nohup env PORT="$APP_PORT" python3 "$ROOT/server.py" "${SERVER_ARGS[@]}" >"$ROOT/data/logs/server.log" 2>&1 &
  echo $! >"$PID_FILE"
  sleep 0.6
  cmd_status
  echo "Logs: $ROOT/data/logs/server.log"
  exit 0
fi

echo "Starting AI RPG Harness web UI on port ${APP_PORT}..."
PORT="$APP_PORT" exec python3 "$ROOT/server.py" "${SERVER_ARGS[@]}"
