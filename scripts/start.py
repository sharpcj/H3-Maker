"""本地发布启动器：环境校验 → 迁移 → 构建前端 → 启动 API + Worker → 健康检查 → 打开浏览器。

用法：python scripts/start.py [--no-build] [--no-browser]

对应技术方案第 3 节：启动器负责校验环境、启动 API 和 Worker、
等待健康检查并打开浏览器；默认绑定回环地址。
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
FRONTEND = REPO_ROOT / "frontend"
STATIC_DIR = FRONTEND / "dist"
API_BASE = "http://127.0.0.1:8737"
HEALTH_URL = f"{API_BASE}/api/v1/health"


def check_environment() -> None:
    missing = [cmd for cmd in ("uv", "pnpm") if shutil.which(cmd) is None]
    if missing:
        print(f"错误：未找到 {', '.join(missing)}，请先安装后重试。", file=sys.stderr)
        sys.exit(1)


def run_step(name: str, command: list[str], cwd: Path) -> None:
    print(f"[{name}] {' '.join(command)}")
    result = subprocess.run(command, cwd=cwd)
    if result.returncode != 0:
        print(f"错误：{name} 失败（exit={result.returncode}）", file=sys.stderr)
        sys.exit(result.returncode)


def wait_for_health(timeout_seconds: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(HEALTH_URL, timeout=2) as response:
                if response.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.5)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="H3 Maker 本地启动器")
    parser.add_argument("--no-build", action="store_true", help="跳过前端构建（复用已有 dist）")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()

    check_environment()

    if not (BACKEND / ".venv").exists():
        run_step("后端依赖", ["uv", "sync"], BACKEND)
    if not (FRONTEND / "node_modules").exists():
        run_step("前端依赖", ["pnpm", "install"], FRONTEND)

    run_step("数据库迁移", ["uv", "run", "alembic", "upgrade", "head"], BACKEND)

    if not args.no_build or not (STATIC_DIR / "index.html").exists():
        run_step("前端构建", ["pnpm", "build"], FRONTEND)

    static_env = {**os.environ, "H3MAKER_STATIC_DIR": str(STATIC_DIR)}
    processes: list[tuple[str, subprocess.Popen]] = [
        (
            "api",
            subprocess.Popen(
                [
                    "uv", "run", "uvicorn", "app.main:app",
                    "--host", "127.0.0.1", "--port", "8737",
                ],
                cwd=BACKEND,
                env=static_env,
            ),
        ),
        ("worker", subprocess.Popen(["uv", "run", "python", "-m", "app.worker"], cwd=BACKEND)),
    ]

    if not wait_for_health():
        print("错误：健康检查超时，API 可能启动失败。", file=sys.stderr)
        for _name, proc in processes:
            proc.terminate()
        return 1

    print(f"\n服务就绪：{API_BASE}")
    if not args.no_browser:
        webbrowser.open(API_BASE)

    def shutdown(signum, _frame):
        for _name, proc in processes:
            if proc.poll() is None:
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
                    print(f"进程 {name} 退出（code={proc.returncode}）")
                    shutdown(None, None)
                    return proc.returncode or 0
            time.sleep(1)
    except KeyboardInterrupt:
        shutdown(None, None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
