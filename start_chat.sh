#!/usr/bin/env bash
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "$0")" && pwd)"
export DATA_DIR="${DATA_DIR:-$ROOT/data_chat}"

_load_safe_env() {
  local env_file="$1"
  [[ -e "$env_file" || -L "$env_file" ]] || return 0
  if [[ -L "$env_file" || ! -f "$env_file" ]]; then
    echo "Refusing to load non-regular or symlinked env file: $env_file" >&2
    return 0
  fi
  local owner mode
  owner="$(stat -c '%u' "$env_file" 2>/dev/null || stat -f '%u' "$env_file" 2>/dev/null || echo "")"
  mode="$(stat -c '%a' "$env_file" 2>/dev/null || stat -f '%Lp' "$env_file" 2>/dev/null || echo "")"
  if [[ -n "$owner" && "$owner" != "$(id -u)" ]]; then
    echo "Refusing to load env file not owned by current user: $env_file" >&2
    return 0
  fi
  if [[ -n "$mode" && "$mode" =~ [0-7][1-7][0-7]|[0-7][0-7][1-7] ]]; then
    echo "Refusing to load permissive env file (expected chmod 600): $env_file (mode $mode)" >&2
    return 0
  fi
  local line key val
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "$line" || "$line" =~ ^[[:space:]]*# ]] && continue
    if [[ "$line" =~ ^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      key="${BASH_REMATCH[2]}"
      val="${BASH_REMATCH[3]}"
      if [[ "$val" =~ ^\"(.*)\"$ ]]; then
        val="${BASH_REMATCH[1]}"
      elif [[ "$val" =~ ^\'(.*)\'$ ]]; then
        val="${BASH_REMATCH[1]}"
      fi
      export "$key=$val"
    fi
  done < "$env_file"
}

_load_safe_env "$DATA_DIR/chat.env"

export DB_PATH="${DB_PATH:-$DATA_DIR/ai_dungeon.db}"
export PORT="${PORT:-7861}"
export HOST="${HOST:-127.0.0.1}"
export LLM_PORT="${LLM_PORT:-8080}"
export LLM_URL="${LLM_URL:-http://127.0.0.1:${LLM_PORT}}"
export CHAT_MODE=1

PID_FILE="$ROOT/.chat_server.pid"
LOCK_FILE="$DATA_DIR/.chat_server.lock"
LOG_DIR="$DATA_DIR/logs"
LOG_FILE="$LOG_DIR/server.log"
LOG_MAX_BYTES=10485760

_curl_probe() {
  local url="$1"
  if [[ -n "${APP_AUTH_TOKEN:-}" ]]; then
    printf 'header = "Authorization: Bearer %s"\n' "$APP_AUTH_TOKEN" | curl -sf --max-time 3 -K - "$url" >/dev/null 2>&1
  else
    curl -sf --max-time 3 "$url" >/dev/null 2>&1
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

_wait_for_pid_exit() {
  local pid="${1:-}"
  local deadline=$((SECONDS + 5))
  while (( SECONDS < deadline )); do
    if ! _is_our_server_pid "$pid"; then
      return 0
    fi
    sleep 0.1
  done
  if _is_our_server_pid "$pid"; then
    kill -9 "$pid" 2>/dev/null || true
  fi
}

_with_lifecycle_lock() {
  mkdir -p "$DATA_DIR"
  chmod 700 "$DATA_DIR" 2>/dev/null || true
  if command -v flock >/dev/null 2>&1; then
    exec 9>"$LOCK_FILE"
    chmod 600 "$LOCK_FILE" 2>/dev/null || true
    flock -w 10 9 || { echo "Timed out waiting for lifecycle lock ($LOCK_FILE)" >&2; return 1; }
    "$@"
    local rc=$?
    exec 9>&-
    return $rc
  fi
  "$@"
}

cmd_status() {
  if curl -sf --max-time 3 "${LLM_URL%/}/health" >/dev/null 2>&1 || curl -sf --max-time 3 "${LLM_URL%/}/v1/models" >/dev/null 2>&1; then
    echo "LLM server   : RUNNING (${LLM_URL})"
  else
    echo "LLM server   : STOPPED (expected at ${LLM_URL})"
  fi
  local probe_host="$HOST"
  [[ "$probe_host" == "0.0.0.0" || "$probe_host" == "::" ]] && probe_host="127.0.0.1"
  if _curl_probe "http://${probe_host}:${PORT}/api/settings"; then
    echo "Chat UI      : RUNNING (http://${probe_host}:${PORT}) [DATA_DIR=${DATA_DIR}]"
  else
    echo "Chat UI      : STOPPED (port ${PORT}) [DATA_DIR=${DATA_DIR}]"
  fi
}

_stop_unlocked() {
  if [[ -f "$PID_FILE" ]]; then
    local pid=""
    pid="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
    if _is_our_server_pid "$pid"; then
      kill "$pid" 2>/dev/null || true
      _wait_for_pid_exit "$pid"
      rm -f "$PID_FILE"
      echo "Stopped Chat UI (PID $pid)"
    elif [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
      echo "Refusing to kill PID $pid (not our server.py); leaving $PID_FILE untouched." >&2
      return 1
    else
      rm -f "$PID_FILE"
      echo "Removed stale PID file ($PID_FILE)."
    fi
  else
    echo "Chat UI is not running (no PID file)."
  fi
}

cmd_stop() {
  _with_lifecycle_lock _stop_unlocked
}

_start_bg_unlocked() {
  _stop_unlocked >/dev/null 2>&1 || true
  mkdir -p "$DATA_DIR" "$DATA_DIR/uploads" "$LOG_DIR"
  chmod 700 "$DATA_DIR" "$DATA_DIR/uploads" "$LOG_DIR" 2>/dev/null || true
  if [[ -f "$LOG_FILE" ]]; then
    local log_size=0
    log_size="$(wc -c < "$LOG_FILE" 2>/dev/null || echo 0)"
    if (( log_size > LOG_MAX_BYTES )); then
      mv -f "$LOG_FILE" "${LOG_FILE}.1" 2>/dev/null || true
    fi
  fi
  local child_pid=""
  (
    umask 077
    : >>"$LOG_FILE"
    chmod 600 "$LOG_FILE" 2>/dev/null || true
    nohup python3 "$ROOT/server.py" ${SERVER_ARGS[@]+"${SERVER_ARGS[@]}"} >>"$LOG_FILE" 2>&1 </dev/null 9>&- &
    echo $! >"$PID_FILE"
    chmod 600 "$PID_FILE" 2>/dev/null || true
  )
  child_pid="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
  local probe_host="$HOST"
  [[ "$probe_host" == "0.0.0.0" || "$probe_host" == "::" ]] && probe_host="127.0.0.1"
  sleep 0.2
  local exec_grace=$((SECONDS + 2))
  local deadline=$((SECONDS + 10))
  while (( SECONDS < deadline )); do
    if ! [[ "$child_pid" =~ ^[0-9]+$ ]] || ! kill -0 "$child_pid" 2>/dev/null; then
      echo "Chat UI exited during startup. Check $LOG_FILE" >&2
      rm -f "$PID_FILE"
      return 1
    fi
    if (( SECONDS >= exec_grace )) && ! _is_our_server_pid "$child_pid"; then
      echo "Chat UI exited during startup. Check $LOG_FILE" >&2
      rm -f "$PID_FILE"
      return 1
    fi
    if _curl_probe "http://${probe_host}:${PORT}/api/settings"; then
      break
    fi
    sleep 0.2
  done
  cmd_status
  echo "Logs: $LOG_FILE"
}

BG=0
SERVER_ARGS=()
for arg in "$@"; do
  case "$arg" in
    status) cmd_status; exit 0 ;;
    stop) cmd_stop; exit 0 ;;
    --bg) BG=1 ;;
    -h|--help)
      echo "Usage: ./start_chat.sh [--bg] [--tailscale] [--allow-unauthenticated] | status | stop"
      echo "Isolated env: DATA_DIR=$DATA_DIR PORT=$PORT LLM_URL=$LLM_URL CHAT_MODE=1"
      echo "Non-loopback binds require APP_AUTH_TOKEN or --allow-unauthenticated (or ALLOW_UNAUTHENTICATED_NON_LOOPBACK=1)."
      echo "Optional search env: SEARXNG_URL, TAVILY_API_KEY, BRAVE_API_KEY (default: DDG HTML)"
      echo "Optional RAG env: EMBEDDING_URL, EMBEDDING_MODEL, EMBEDDING_API_KEY, RERANK_URL, RERANK_MODEL"
      exit 0
      ;;
    *)
      SERVER_ARGS+=("$arg")
      ;;
  esac
done

mkdir -p "$DATA_DIR" "$DATA_DIR/uploads" "$LOG_DIR"
chmod 700 "$DATA_DIR" "$DATA_DIR/uploads" "$LOG_DIR" 2>/dev/null || true

if [[ ! -f "$DB_PATH" ]]; then
  echo "Notice: $DB_PATH not found. Run: python3 import_ds_chat.py" >&2
fi

if [[ "$BG" -eq 1 ]]; then
  _with_lifecycle_lock _start_bg_unlocked
  exit $?
else
  echo "Starting isolated Chat UI at http://${HOST}:${PORT} (DATA_DIR=${DATA_DIR})"
  exec python3 "$ROOT/server.py" ${SERVER_ARGS[@]+"${SERVER_ARGS[@]}"}
fi
