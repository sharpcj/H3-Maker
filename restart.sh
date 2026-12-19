#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_FILE="/tmp/h3-start.log"

if [[ "${1:-}" == "--build" ]]; then
  echo "[restart] 正在构建前端..."
  (cd "$ROOT_DIR/frontend" && npm run build)
fi

echo "[restart] 正在停止旧的后端与 Worker 进程..."
pkill -f "app.worker" 2>/dev/null || true
pkill -f "scripts/start.py" 2>/dev/null || true
pkill -f "uvicorn app.main:app --host 127.0.0.1 --port 8737" 2>/dev/null || true
sleep 1

echo "[restart] 正在后台启动 H3-Maker..."
cd "$ROOT_DIR/backend"
nohup python3 "$ROOT_DIR/scripts/start.py" --no-build --no-browser > "$LOG_FILE" 2>&1 &

for _ in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:8737/api/v1/health >/dev/null 2>&1; then
    echo "[restart] 服务已就绪：http://127.0.0.1:8737 (日志: $LOG_FILE)"
    exit 0
  fi
  sleep 0.5
done

echo "[restart] 等待服务就绪超时，请检查日志：$LOG_FILE" >&2
tail -n 20 "$LOG_FILE" >&2 || true
exit 1
