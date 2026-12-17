"""开发模式统一启动脚本：后端 API（热重载）+ Worker + 前端 Vite。

用法：python scripts/dev.py
依赖：uv（后端）、pnpm（前端）。首次运行前执行：
    cd backend && uv sync
    cd frontend && pnpm install
"""

from __future__ import annotations

import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
FRONTEND = REPO_ROOT / "frontend"


def require(command: str) -> None:
    if shutil.which(command) is None:
        print(f"错误：未找到 {command}，请先安装。", file=sys.stderr)
        sys.exit(1)


def main() -> int:
    require("uv")
    require("pnpm")

    if not (BACKEND / ".venv").exists():
        print("初始化后端虚拟环境（uv sync）…")
        subprocess.run(["uv", "sync"], cwd=BACKEND, check=True)
    if not (FRONTEND / "node_modules").exists():
        print("安装前端依赖（pnpm install）…")
        subprocess.run(["pnpm", "install"], cwd=FRONTEND, check=True)

    # 在 API/Worker 读取模型前同步数据库，包括素材导入参数等新增字段。
    subprocess.run(["uv", "run", "alembic", "upgrade", "head"], cwd=BACKEND, check=True)

    processes: list[tuple[str, subprocess.Popen]] = [
        (
            "api",
            subprocess.Popen(
                ["uv", "run", "uvicorn", "app.main:app", "--reload", "--port", "8737"],
                cwd=BACKEND,
            ),
        ),
        ("worker", subprocess.Popen(["uv", "run", "python", "-m", "app.worker"], cwd=BACKEND)),
        ("web", subprocess.Popen(["pnpm", "dev"], cwd=FRONTEND)),
    ]

    print("\n开发服务已启动：")
    print("  前端工作台  http://localhost:5173")
    print("  API 文档    http://localhost:8737/api/docs")
    print("  按 Ctrl+C 停止全部服务\n")

    def shutdown(signum, _frame):
        for name, proc in processes:
            if proc.poll() is None:
                print(f"停止 {name} …")
                proc.send_signal(signal.SIGINT if sys.platform != "win32" else signal.SIGTERM)
        for _name, proc in processes:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()

    signal.signal(signal.SIGINT, shutdown)
    try:
        while True:
            for name, proc in processes:
                if proc.poll() is not None:
                    print(f"进程 {name} 已退出（code={proc.returncode}），停止其余进程。")
                    shutdown(None, None)
                    return proc.returncode or 0
            time.sleep(1)
    except KeyboardInterrupt:
        shutdown(None, None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
