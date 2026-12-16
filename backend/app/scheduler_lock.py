"""跨平台单调度器锁（技术方案 7.2：启动时防止同一数据目录重复启动调度器）。

POSIX 用 fcntl.flock，Windows 用 msvcrt.locking；锁随进程退出自动释放。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

if sys.platform == "win32":  # pragma: no cover - 平台分支
    import msvcrt
else:
    import fcntl


class SchedulerLock:
    def __init__(self, lock_path: Path) -> None:
        self._path = lock_path
        self._fh = None

    def acquire(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self._path.open("w")
        try:
            self._lock()
        except OSError:
            self._fh.close()
            self._fh = None
            raise RuntimeError(
                f"检测到另一个调度 Worker 正在使用数据目录：{self._path}。"
                "同一数据目录只允许启动一个调度器。"
            ) from None
        self._fh.write(str(os.getpid()))
        self._fh.flush()

    def _lock(self) -> None:
        assert self._fh is not None
        if sys.platform == "win32":  # pragma: no cover
            msvcrt.locking(self._fh.fileno(), msvcrt.LK_NLCK, 1)
        else:
            fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def release(self) -> None:
        if self._fh is not None:
            try:
                if sys.platform == "win32":  # pragma: no cover
                    msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
            finally:
                self._fh.close()
                self._fh = None

    def __enter__(self) -> SchedulerLock:
        self.acquire()
        return self

    def __exit__(self, *exc_info) -> None:
        self.release()
