"""Worker 进程入口。

用法：
    python -m app.worker            # 常驻调度
    python -m app.worker --once     # 只执行一轮领取与调度（测试/CI 用）
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys

from .config import get_settings
from .db import Database
from . import handlers, mock_handler, render_handlers  # noqa: F401  注册全部任务处理器
from .jobs_registry import registered_kinds
from .scheduler import JobScheduler
from .scheduler_lock import SchedulerLock


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="H3 Maker 任务 Worker")
    parser.add_argument("--once", action="store_true", help="只执行一轮调度后退出")
    parser.add_argument("--no-lock", action="store_true", help="跳过单调度器锁（仅限测试）")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [worker] %(message)s",
    )

    settings = get_settings()
    settings.ensure_data_dirs()
    db = Database(settings.db_path)
    scheduler = JobScheduler(db, settings)

    if args.once:
        claimed = scheduler.run_once()
        # 等待本轮提交的任务执行完成（模拟任务耗时短）
        scheduler._wait_in_flight()
        print(f"本轮领取任务数: {claimed}")
        return 0

    lock = SchedulerLock(settings.data_dir / "scheduler.lock")
    if not args.no_lock:
        try:
            lock.acquire()
        except RuntimeError as exc:
            print(f"错误: {exc}", file=sys.stderr)
            return 1

    stop_requested = False

    def handle_signal(signum, _frame):
        nonlocal stop_requested
        stop_requested = True
        logging.info("收到信号 %s，停止调度…", signum)
        scheduler.stop()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    logging.info(
        "Worker 启动: id=%s 并发=%d 轮询=%.1fs 租约=%.0fs 已注册类型=%s",
        scheduler.worker_id,
        settings.worker_max_concurrent_jobs,
        settings.worker_poll_interval,
        settings.worker_lease_seconds,
        registered_kinds(),
    )
    try:
        scheduler.run_forever()
    finally:
        if not args.no_lock:
            lock.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
