#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
LLM_PORT="${LLM_PORT:-8080}"
LLM_URL="${LLM_URL:-http://127.0.0.1:${LLM_PORT}}"
APP_HOST="${HOST:-127.0.0.1}"
APP_PORT="${PORT:-7860}"
PID_FILE="$ROOT/.server.pid"
LOCK_FILE="$ROOT/data/.server.lock"
LOG_MAX_BYTES=10485760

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

_curl_probe() {
  local url="$1"
  if [[ -n "${APP_AUTH_TOKEN:-}" ]]; then
    printf 'header = "Authorization: Bearer %s"\n' "$APP_AUTH_TOKEN" | curl -sf --max-time 3 -K - "$url" >/dev/null 2>&1
  else
    curl -sf --max-time 3 "$url" >/dev/null 2>&1
  fi
}

_server_bound_tailscale() {
  if [[ "$APP_HOST" != "127.0.0.1" && "$APP_HOST" != "localhost" && "$APP_HOST" != "::1" ]]; then
    return 0
  fi
  if [[ -f "$PID_FILE" ]]; then
    local pid=""
    pid="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
    if [[ "$pid" =~ ^[0-9]+$ && -r "/proc/$pid/cmdline" ]]; then
      if tr '\0' '\n' < "/proc/$pid/cmdline" 2>/dev/null | grep -qx -- '--tailscale'; then
        return 0
      fi
    fi
  fi
  return 1
}

cmd_status() {
  local llm_base="${LLM_URL:-http://127.0.0.1:${LLM_PORT}}"
  if curl -sf --max-time 3 "${llm_base%/}/health" >/dev/null 2>&1 || curl -sf --max-time 3 "${llm_base%/}/v1/models" >/dev/null 2>&1; then
    echo "LLM server   : RUNNING (${llm_base})"
  else
    echo "LLM server   : STOPPED (expected at ${llm_base})"
  fi
  local probe_host="$APP_HOST"
  if [[ "$probe_host" == "0.0.0.0" || "$probe_host" == "::" ]]; then
    probe_host="127.0.0.1"
  fi
  if _curl_probe "http://${probe_host}:${APP_PORT}/api/llm/status"; then
    echo "Web UI       : RUNNING (http://${probe_host}:${APP_PORT})"
    if _server_bound_tailscale && command -v tailscale >/dev/null 2>&1; then
      ts_ip=$(tailscale ip -4 2>/dev/null | head -n1 || true)
      if [[ -n "$ts_ip" ]]; then
        echo "Phone/TS URL : http://${ts_ip}:${APP_PORT}"
      fi
    fi
  else
    echo "Web UI       : STOPPED (port ${APP_PORT})"
  fi
}

_is_our_server_pid() {
  local pid="${1:-}"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  if [[ -r "/proc/$pid/cmdline" ]]; then
    local args=()
    while IFS= read -r -d '' item; do
      args+=("$item")
    done < "/proc/$pid/cmdline"
    (( ${#args[@]} >= 2 )) || return 1
    [[ "$(basename "${args[0]}")" == python* ]] || return 1
    local cwd=""
    cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
    if [[ -r "/proc/$pid/environ" ]]; then
      if tr '\0' '\n' < "/proc/$pid/environ" 2>/dev/null | grep -qx 'CHAT_MODE=1'; then
        return 1
      fi
    fi
    local a
    for a in "${args[@]:1}"; do
      if [[ "$a" == "$ROOT/server.py" ]]; then
        return 0
      fi
      if [[ ("$a" == "server.py" || "$a" == "./server.py") && "$cwd" == "$ROOT" ]]; then
        return 0
      fi
    done
    return 1
  fi
  local cmdline=""
  cmdline="$(ps -p "$pid" -o args= 2>/dev/null || true)"
  [[ "$cmdline" == *python* && "$cmdline" == *"server.py"* ]]
}

_wait_for_pids_exit() {
  local pids=("$@")
  local deadline=$((SECONDS + 5))
  while (( SECONDS < deadline )); do
    local alive=0
    for p in "${pids[@]}"; do
      if _is_our_server_pid "$p"; then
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
    if _is_our_server_pid "$p"; then
      kill -9 "$p" 2>/dev/null || true
    fi
  done
}

_stop_unlocked() {
  local stopped=0
  local pidfile_pid=""
  local pids_to_wait=()
  if [[ -f "$PID_FILE" ]]; then
    local pid=""
    pid="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
    if _is_our_server_pid "$pid"; then
      kill "$pid" 2>/dev/null || true
      pids_to_wait+=("$pid")
      pidfile_pid="$pid"
      echo "Stopped Web UI (PID $pid)"
      stopped=1
    elif [[ -n "$pid" ]]; then
      echo "Ignoring stale PID file ($pid is not this server.py)" >&2
    fi
    rm -f "$PID_FILE"
  fi
  local extra_pids
  extra_pids="$(ps -eo pid,args | awk '$2 ~ /python/ { for (i=3; i<=NF; i++) if ($i ~ /(^|\/)server\.py$/) { print $1; break } }')"
  if [[ -n "$extra_pids" ]]; then
    local extra_stopped=0
    local ep
    for ep in $extra_pids; do
      if [[ -n "$pidfile_pid" && "$ep" == "$pidfile_pid" ]]; then
        continue
      fi
      if _is_our_server_pid "$ep"; then
        kill "$ep" 2>/dev/null || true
        pids_to_wait+=("$ep")
        extra_stopped=1
        stopped=1
      fi
    done
    if [[ "$extra_stopped" -eq 1 ]]; then
      echo "Stopped Web UI"
    fi
  fi
  if (( ${#pids_to_wait[@]} > 0 )); then
    _wait_for_pids_exit "${pids_to_wait[@]}"
  fi
  if [[ "$stopped" -eq 0 ]]; then
    echo "No background Web UI running"
  fi
}

_with_lifecycle_lock() {
  mkdir -p "$ROOT/data"
  chmod 700 "$ROOT/data" 2>/dev/null || true
  if command -v flock >/dev/null 2>&1; then
    (
      exec 9>"$LOCK_FILE"
      flock -w 15 9 || { echo "Timed out waiting for server lifecycle lock" >&2; exit 1; }
      "$@"
    )
  else
    "$@"
  fi
}

cmd_stop() {
  _with_lifecycle_lock _stop_unlocked
}

_start_bg_unlocked() {
  _stop_unlocked >/dev/null 2>&1 || true
  mkdir -p "$ROOT/data/logs"
  chmod 700 "$ROOT/data/logs" 2>/dev/null || true
  local log_file="$ROOT/data/logs/server.log"
  if [[ -f "$log_file" ]]; then
    local log_size=0
    log_size="$(wc -c < "$log_file" 2>/dev/null || echo 0)"
    if (( log_size > LOG_MAX_BYTES )); then
      mv -f "$log_file" "${log_file}.1" 2>/dev/null || true
    fi
  fi
  local child_pid=""
  (
    umask 077
    : >>"$log_file"
    chmod 600 "$log_file" 2>/dev/null || true
    nohup env PORT="$APP_PORT" LLM_URL="$LLM_URL" python3 "$ROOT/server.py" ${SERVER_ARGS[@]+"${SERVER_ARGS[@]}"} >>"$log_file" 2>&1 </dev/null 9>&- &
    echo $! >"$PID_FILE"
    chmod 600 "$PID_FILE" 2>/dev/null || true
  )
  child_pid="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
  local probe_host="$APP_HOST"
  if [[ "$probe_host" == "0.0.0.0" || "$probe_host" == "::" ]]; then
    probe_host="127.0.0.1"
  fi
  sleep 0.2
  local exec_grace=$((SECONDS + 2))
  local deadline=$((SECONDS + 10))
  while (( SECONDS < deadline )); do
    if ! [[ "$child_pid" =~ ^[0-9]+$ ]] || ! kill -0 "$child_pid" 2>/dev/null; then
      echo "Web UI exited during startup. Check $log_file" >&2
      rm -f "$PID_FILE"
      return 1
    fi
    if (( SECONDS >= exec_grace )) && ! _is_our_server_pid "$child_pid"; then
      echo "Web UI exited during startup. Check $log_file" >&2
      rm -f "$PID_FILE"
      return 1
    fi
    if _curl_probe "http://${probe_host}:${APP_PORT}/api/llm/status"; then
      break
    fi
    sleep 0.2
  done
  cmd_status
  echo "Logs: $log_file"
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
      python3 -m unittest discover -v -p "test_*.py"
      node --check "$ROOT/aidungeon_importer.mjs"
      node --check "$ROOT/static/app.js"
      exit 0
      ;;
    --bg)
      BG_MODE=1
      ;;
    *)
      SERVER_ARGS+=("$arg")
      ;;
  esac
done

if [[ "$BG_MODE" -eq 1 ]]; then
  _with_lifecycle_lock _start_bg_unlocked
  exit $?
fi

echo "Starting AI RPG Harness web UI on port ${APP_PORT}..."
PORT="$APP_PORT" LLM_URL="$LLM_URL" exec python3 "$ROOT/server.py" ${SERVER_ARGS[@]+"${SERVER_ARGS[@]}"}
