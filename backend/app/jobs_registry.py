"""任务处理器注册表与上下文。

API 只提交工作和读取结果；实际执行发生在 Worker 进程内（技术方案第 3 节）。
处理器在独立线程中运行，拥有自己的数据库会话；取消检查由上下文提供。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from sqlalchemy.orm import Session


class JobCancelled(Exception):
    """处理器主动抛出，表示任务在步骤边界被取消。"""


@dataclass
class JobContext:
    """传给处理器的执行上下文。"""

    job_id: str
    kind: str
    payload: dict
    project_id: str | None
    attempt_no: int
    session_factory: Callable[[], Session]
    storage_root: Path
    # 处理器可调用：检查取消意图（读数据库标记，由 API 置位）
    cancel_check: Callable[[], bool] = field(default=lambda: False)


class JobHandler(Protocol):
    def __call__(self, ctx: JobContext) -> dict: ...


_REGISTRY: dict[str, tuple[JobHandler, bool]] = {}


def register_handler(kind: str, *, idempotent_local: bool = False):
    """注册处理器。idempotent_local=True 表示纯本地、可安全重跑的任务，
    租约过期恢复时允许直接重新入队（技术方案 7.2：禁止无条件重跑）。"""

    def decorator(fn: JobHandler) -> JobHandler:
        _REGISTRY[kind] = (fn, idempotent_local)
        return fn

    return decorator


def get_handler(kind: str) -> JobHandler:
    try:
        return _REGISTRY[kind][0]
    except KeyError:
        raise KeyError(f"未注册的任务类型: {kind}") from None


def is_idempotent_local(kind: str) -> bool:
    return _REGISTRY.get(kind, (None, False))[1]


def registered_kinds() -> list[str]:
    return sorted(_REGISTRY)
