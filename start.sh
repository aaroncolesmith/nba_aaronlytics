#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
#  NBA Aaronlytics — Startup Script
#  Usage:  ./start.sh
#  Stops any existing instances, then starts backend + frontend.
# ─────────────────────────────────────────────────────────────────────────────

set -euo pipefail

# ── Colors ────────────────────────────────────────────────────────────────────
BOLD='\033[1m'
DIM='\033[2m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
RED='\033[0;31m'
RESET='\033[0m'

BACKEND_PORT=8008
FRONTEND_PORT=5173
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ── Kill anything already using our ports ────────────────────────────────────
kill_port() {
  local port=$1
  local pids
  pids=$(lsof -ti tcp:"$port" 2>/dev/null || true)
  if [[ -n "$pids" ]]; then
    echo -e "  ${YELLOW}⚡ Killing existing process(es) on port $port (PID: $pids)${RESET}"
    echo "$pids" | xargs kill -9 2>/dev/null || true
    sleep 0.5
  fi
}

# ── Cleanup on exit ───────────────────────────────────────────────────────────
cleanup() {
  echo -e "\n${DIM}  Shutting down all processes...${RESET}"
  kill 0
}
trap cleanup EXIT

# ── Wait for a port to open ───────────────────────────────────────────────────
wait_for_port() {
  local port=$1
  local name=$2
  local attempts=0
  local max=40
  while ! nc -z 127.0.0.1 "$port" 2>/dev/null; do
    sleep 0.5
    attempts=$((attempts + 1))
    if [[ $attempts -ge $max ]]; then
      echo -e "${RED}  ✗ $name did not start in time on port $port${RESET}"
      exit 1
    fi
  done
}

# ─────────────────────────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}${CYAN}  🏀 NBA Aaronlytics${RESET}"
echo -e "${DIM}  ─────────────────────────────────────────${RESET}"
echo ""

# ── Ollama status (informational only) ───────────────────────────────────────
echo -e "${DIM}  Checking Ollama...${RESET}"
if curl -s --max-time 2 http://localhost:11434/api/tags > /dev/null 2>&1; then
  MODEL_COUNT=$(curl -s http://localhost:11434/api/tags | python3 -c "import sys,json; d=json.load(sys.stdin); print(len(d.get('models',[])))" 2>/dev/null || echo "?")
  echo -e "${GREEN}  ✓ Ollama is running${RESET}${DIM} — $MODEL_COUNT model(s) available${RESET}"
else
  echo -e "${YELLOW}  ⚠ Ollama not detected (AI model selector will be hidden)${RESET}"
fi
echo ""

# ── Kill stale processes ──────────────────────────────────────────────────────
echo -e "${DIM}  Clearing ports...${RESET}"
kill_port $BACKEND_PORT
kill_port $FRONTEND_PORT
echo -e "${GREEN}  ✓ Ports clear${RESET}"
echo ""

# ── Backend ───────────────────────────────────────────────────────────────────
echo -e "${CYAN}  [ Backend ]${RESET} Starting FastAPI on port ${BOLD}$BACKEND_PORT${RESET}..."
(
  cd "$SCRIPT_DIR"
  source venv/bin/activate
  cd backend
  while true; do
    uvicorn main:app --host 0.0.0.0 --port $BACKEND_PORT 2>&1 | sed 's/^/  [backend] /'
    echo -e "${YELLOW}  [backend] Uvicorn exited — restarting in 1s...${RESET}"
    sleep 1
  done
) &

wait_for_port $BACKEND_PORT "Backend"
echo -e "${GREEN}  ✓ Backend ready${RESET} → http://localhost:$BACKEND_PORT"
echo ""

# ── Frontend ──────────────────────────────────────────────────────────────────
echo -e "${CYAN}  [ Frontend ]${RESET} Starting Vite on port ${BOLD}$FRONTEND_PORT${RESET}..."
(
  cd "$SCRIPT_DIR/frontend"
  while true; do
    npm run dev -- --host 0.0.0.0 --port $FRONTEND_PORT 2>&1 | sed 's/^/  [frontend] /'
    echo -e "${YELLOW}  [frontend] Vite exited — restarting in 1s...${RESET}"
    sleep 1
  done
) &

wait_for_port $FRONTEND_PORT "Frontend"
echo -e "${GREEN}  ✓ Frontend ready${RESET} → http://localhost:$FRONTEND_PORT"
echo ""

# ── All up ────────────────────────────────────────────────────────────────────
echo -e "${DIM}  ─────────────────────────────────────────${RESET}"
echo -e "${GREEN}${BOLD}  🟢 All systems go!${RESET}"
echo -e "${DIM}  Press Ctrl+C to stop everything.${RESET}"
echo ""

wait
