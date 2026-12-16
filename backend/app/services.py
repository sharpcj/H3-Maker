"""业务服务层：项目与运行提交。

约束（技术方案第 6/7 节）：
- API 在同一事务内创建业务运行记录和任务记录。
- 可编辑对象使用 revision 乐观锁，冲突时返回 409。
- 适配器/Worker 不直接修改项目业务状态；这里只负责提交与查询。
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .domain import (
    Job,
    JobStatus,
    Project,
    ProjectStatus,
    RunStatus,
    StepRun,
    StepStatus,
    WorkflowRun,
)


@dataclass
class Page:
    items: list
    total: int
    page: int
    page_size: int


def paginate_query(session: Session, stmt, page: int, page_size: int) -> tuple[list, int]:
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = (
        session.execute(stmt.limit(page_size).offset((page - 1) * page_size))
        .unique()
        .scalars()
        .all()
    )
    return list(rows), total


# ---------- 项目 ----------


def create_project(session: Session, name: str, goal: str = "") -> Project:
    project = Project(name=name.strip(), goal=goal.strip())
    session.add(project)
    session.flush()
    return project


def list_projects(session: Session, page: int, page_size: int, status: str | None) -> Page:
    stmt = select(Project).order_by(Project.created_at.desc())
    if status:
        stmt = stmt.where(Project.status == status)
    items, total = paginate_query(session, stmt, page, page_size)
    return Page(items=items, total=total, page=page, page_size=page_size)


def get_project_or_404(session: Session, project_id: str) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "项目不存在"})
    return project


def update_project(
    session: Session,
    project: Project,
    *,
    revision: int,
    name: str | None = None,
    goal: str | None = None,
    status: str | None = None,
) -> Project:
    """乐观锁更新：revision 不匹配时拒绝，避免多窗口覆盖。"""
    if status is not None and status not in {s.value for s in ProjectStatus}:
        raise HTTPException(status_code=422, detail={"code": "invalid_status", "message": "无效的项目状态"})
    from sqlalchemy import update as sa_update

    result = session.execute(
        sa_update(Project)
        .where(Project.id == project.id, Project.revision == revision)
        .values(
            name=name.strip() if name is not None else Project.name,
            goal=goal.strip() if goal is not None else Project.goal,
            status=status if status is not None else Project.status,
            revision=Project.revision + 1,
        )
    )
    if result.rowcount != 1:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "revision_conflict",
                "message": f"版本冲突：当前 revision={project.revision}，请重新加载后再提交",
            },
        )
    session.expire_all()
    return session.get(Project, project.id)


# ---------- 运行提交 ----------


def submit_run(session: Session, project: Project, kind: str, input_snapshot: dict) -> tuple[WorkflowRun, Job]:
    """同一事务内创建 WorkflowRun + StepRun + Job（技术方案 7.2）。"""
    from .jobs_registry import get_handler

    if project.status != ProjectStatus.active.value:
        raise HTTPException(
            status_code=409,
            detail={"code": "project_not_active", "message": "项目已归档，不能提交新的运行"},
        )
    # 提交前校验处理器已注册，避免产生无法执行的任务
    try:
        get_handler(kind)
    except KeyError:
        raise HTTPException(
            status_code=422,
            detail={"code": "unknown_job_kind", "message": f"未注册的任务类型: {kind}"},
        ) from None

    run = WorkflowRun(project_id=project.id, kind=kind, status=RunStatus.queued.value, input_snapshot=input_snapshot)
    session.add(run)
    session.flush()  # 取得 run.id

    session.add(
        StepRun(
            run_id=run.id,
            seq=1,
            name="mock_generate",
            status=StepStatus.pending.value,
            input_snapshot=input_snapshot,
        )
    )

    job = Job(
        kind=kind,
        project_id=project.id,
        run_id=run.id,
        status=JobStatus.queued.value,
        payload=input_snapshot,
    )
    session.add(job)
    session.flush()
    return run, job


def cancel_job(session: Session, job: Job) -> Job:
    """取消意图置位；不承诺远端实际取消（技术方案 6.10）。"""
    if job.status in {
        JobStatus.succeeded.value,
        JobStatus.failed.value,
        JobStatus.cancelled.value,
        JobStatus.needs_attention.value,
    }:
        raise HTTPException(
            status_code=409,
            detail={"code": "job_not_cancellable", "message": f"任务已处于终态：{job.status}"},
        )
    job.cancel_requested = True
    if job.status == JobStatus.queued.value:
        # 排队任务尚未执行，直接置为取消（Worker 领取时也会跳过）
        job.status = JobStatus.cancelled.value
        from .domain import utcnow

        job.finished_at = utcnow()
    return job
