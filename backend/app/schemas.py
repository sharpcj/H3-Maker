"""API 请求/响应模型（Pydantic）。

统一约定（技术方案第 9 节）：
- 分页参数 page/page_size，响应带 total；
- 结构化错误 {code, message}（由 HTTPException detail 承载）；
- 耗时命令返回 202 + job_id + run_id。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    goal: str = Field(default="", max_length=4000)


class ProjectUpdate(BaseModel):
    revision: int
    name: str | None = Field(default=None, min_length=1, max_length=200)
    goal: str | None = Field(default=None, max_length=4000)
    status: Literal["active", "archived"] | None = None


class ProjectOut(BaseModel):
    id: str
    name: str
    goal: str
    status: str
    revision: int
    created_at: datetime
    updated_at: datetime


class RunSubmit(BaseModel):
    kind: Literal["mock_generation"] = "mock_generation"
    input: dict[str, Any] = Field(default_factory=dict)


class StepRunOut(BaseModel):
    id: str
    seq: int
    name: str
    status: str
    output: dict[str, Any] | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class JobOut(BaseModel):
    id: str
    kind: str
    project_id: str | None
    run_id: str | None
    status: str
    attempt: int
    cancel_requested: bool
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class RunOut(BaseModel):
    id: str
    project_id: str
    kind: str
    status: str
    input_snapshot: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None = None
    steps: list[StepRunOut] = []
    jobs: list[JobOut] = []


class RunAccepted(BaseModel):
    run_id: str
    job_id: str
    status: str


class PageMeta(BaseModel):
    total: int
    page: int
    page_size: int


class ProjectPage(BaseModel):
    items: list[ProjectOut]
    meta: PageMeta


class JobPage(BaseModel):
    items: list[JobOut]
    meta: PageMeta


class HealthOut(BaseModel):
    status: str
    app: str
    version: str
    db: str
    worker_kinds: list[str]
