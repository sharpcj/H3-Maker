"""业务服务层：项目与运行提交。

约束（技术方案第 6/7 节）：
- API 在同一事务内创建业务运行记录和任务记录。
- 可编辑对象使用 revision 乐观锁，冲突时返回 409。
- 适配器/Worker 不直接修改项目业务状态；这里只负责提交与查询。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from .domain import (
    AnalysisRevision,
    Asset,
    CompositionRevision,
    Job,
    JobAttempt,
    JobStatus,
    LyricsRevision,
    Project,
    PromptRevision,
    PublishRun,
    Render,
    Shot,
    ShotOutput,
    StoryboardRevision,
    RunStatus,
    StepRun,
    StepStatus,
    Task,
    TaskStatus,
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


def create_project(
    session: Session, name: str, description: str = "", cover_asset_id: str | None = None
) -> Project:
    project = Project(name=name.strip(), description=description.strip(), cover_asset_id=cover_asset_id)
    session.add(project)
    session.flush()
    return project


def list_projects(session: Session, page: int, page_size: int) -> Page:
    stmt = select(Project).order_by(Project.created_at.desc())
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
    description: str | None = None,
    cover_asset_id: str | None = None,
) -> Project:
    """乐观锁更新：revision 不匹配时拒绝，避免多窗口覆盖。"""
    from sqlalchemy import update as sa_update

    result = session.execute(
        sa_update(Project)
        .where(Project.id == project.id, Project.revision == revision)
        .values(
            name=name.strip() if name is not None else Project.name,
            description=description.strip() if description is not None else Project.description,
            cover_asset_id=cover_asset_id if cover_asset_id is not None else Project.cover_asset_id,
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


def _cleanup_tasks(session: Session, storage_root: Path, task_ids: list[str]) -> None:
    """按外键依赖顺序级联清理指定任务的全部流水线数据与生成产物文件。

    任务引用的媒体库素材（参考音频/视频、镜头驱动音频）属于用户资产，保留不删，
    仅清理任务生成的视频产物。
    """
    if not task_ids:
        return
    storyboard_ids = list(session.execute(
        select(StoryboardRevision.id).where(StoryboardRevision.task_id.in_(task_ids))
    ).scalars().all())
    shot_ids = (
        list(session.execute(
            select(Shot.id).where(Shot.storyboard_revision_id.in_(storyboard_ids))
        ).scalars().all())
        if storyboard_ids else []
    )
    run_ids = list(session.execute(
        select(WorkflowRun.id).where(WorkflowRun.task_id.in_(task_ids))
    ).scalars().all())
    job_ids = list(session.execute(
        select(Job.id).where(or_(Job.task_id.in_(task_ids), Job.run_id.in_(run_ids)))
    ).scalars().all())
    render_ids = list(session.execute(
        select(Render.id).where(Render.task_id.in_(task_ids))
    ).scalars().all())

    generated_asset_ids: set[str] = set()
    if shot_ids:
        generated_asset_ids.update(
            asset_id for asset_id in session.execute(
                select(ShotOutput.video_asset_id).where(ShotOutput.shot_id.in_(shot_ids))
            ).scalars().all() if asset_id
        )
    generated_asset_ids.update(
        asset_id for asset_id in session.execute(
            select(Render.video_asset_id).where(Render.task_id.in_(task_ids))
        ).scalars().all() if asset_id
    )

    if job_ids:
        session.execute(delete(JobAttempt).where(JobAttempt.job_id.in_(job_ids)))
    if run_ids:
        session.execute(delete(StepRun).where(StepRun.run_id.in_(run_ids)))
    if render_ids:
        session.execute(delete(PublishRun).where(PublishRun.render_id.in_(render_ids)))
    session.execute(delete(Job).where(or_(Job.task_id.in_(task_ids), Job.run_id.in_(run_ids))))
    if run_ids:
        session.execute(delete(WorkflowRun).where(WorkflowRun.id.in_(run_ids)))
    if shot_ids:
        session.execute(delete(PromptRevision).where(PromptRevision.shot_id.in_(shot_ids)))
        session.execute(delete(ShotOutput).where(ShotOutput.shot_id.in_(shot_ids)))
    if storyboard_ids:
        session.execute(delete(Shot).where(Shot.storyboard_revision_id.in_(storyboard_ids)))
    session.execute(delete(Render).where(Render.task_id.in_(task_ids)))
    session.execute(delete(CompositionRevision).where(CompositionRevision.task_id.in_(task_ids)))
    session.execute(delete(StoryboardRevision).where(StoryboardRevision.task_id.in_(task_ids)))
    session.execute(delete(LyricsRevision).where(LyricsRevision.task_id.in_(task_ids)))
    session.execute(delete(AnalysisRevision).where(AnalysisRevision.task_id.in_(task_ids)))

    for asset_id in generated_asset_ids:
        asset = session.get(Asset, asset_id)
        if asset is None:
            continue
        path = storage_root / asset.managed_path
        if path.is_file():
            path.unlink()
        session.delete(asset)


def delete_project(session: Session, storage_root: Path, project: Project) -> None:
    """删除项目：级联清理任务及其全部流水线数据与生成产物文件。"""
    _cleanup_tasks(session, storage_root, [task.id for task in project.tasks])
    session.delete(project)  # 任务经 ORM 关系级联删除


def delete_task(session: Session, storage_root: Path, task: Task) -> None:
    """删除单个任务：级联清理其全部流水线数据与生成产物文件。"""
    _cleanup_tasks(session, storage_root, [task.id])
    session.delete(task)


# ---------- 任务 ----------


def create_task(session: Session, project: Project, body) -> Task:
    from .domain import resolve_pipeline

    _, stages = resolve_pipeline(body.duration_seconds, body.reference_audio_asset_id)
    task = Task(
        project_id=project.id,
        name=body.name.strip(),
        status=stages[0],
        reference_image_ids=body.reference_image_ids or [],
        reference_audio_asset_id=body.reference_audio_asset_id,
        reference_video_asset_ids=body.reference_video_asset_ids or [],
        brief=(body.brief or "").strip(),
        prompt=body.prompt or "",
        model=body.model,
        resolution=body.resolution,
        aspect_ratio=body.aspect_ratio,
        duration_seconds=body.duration_seconds,
        iteration_steps=body.iteration_steps,
        watermark=body.watermark,
    )
    session.add(task)
    session.flush()
    return task


def get_task_or_404(session: Session, task_id: str) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "任务不存在"})
    return task


def task_stage_detail(session: Session, task_id: str) -> tuple[str, dict]:
    """从持久化产物派生任务当前流水线阶段与明细（第一个未完成阶段）。"""
    direct_job = session.scalar(
        select(Job)
        .where(
            Job.task_id == task_id,
            Job.kind == "direct_video_generation",
            Job.status == JobStatus.succeeded.value,
        )
        .order_by(Job.finished_at.desc())
        .limit(1)
    )
    if direct_job is not None:
        asset_id = (direct_job.payload or {}).get("result", {}).get("asset_id")
        return TaskStatus.publish.value, {"output_video_asset_id": asset_id}

    analysis = session.scalar(
        select(AnalysisRevision)
        .where(AnalysisRevision.task_id == task_id)
        .order_by(AnalysisRevision.created_at.desc())
        .limit(1)
    )
    lyrics = session.scalar(
        select(LyricsRevision)
        .where(LyricsRevision.task_id == task_id)
        .order_by(LyricsRevision.created_at.desc())
        .limit(1)
    )
    # 歌曲分析可跳过（纯音乐直接贴歌词）：已有歌词即视为过该阶段
    if analysis is None and lyrics is None:
        return TaskStatus.audio_analysis.value, {}

    storyboard = session.scalar(
        select(StoryboardRevision)
        .where(StoryboardRevision.task_id == task_id)
        .order_by(StoryboardRevision.created_at.desc())
        .limit(1)
    )
    if storyboard is None:
        return TaskStatus.shot_breakdown.value, {}

    shots = list(storyboard.shots)
    shot_ids = [shot.id for shot in shots]
    outputs_by_shot: dict[str, list] = {}
    if shot_ids:
        for output in session.execute(
            select(ShotOutput).where(ShotOutput.shot_id.in_(shot_ids))
        ).scalars():
            outputs_by_shot.setdefault(output.shot_id, []).append(output)
    selected = sum(
        1 for shot in shots if any(output.is_selected for output in outputs_by_shot.get(shot.id, []))
    )
    detail: dict = {"shots": len(shots), "selected": selected}
    if not shots or selected < len(shots):
        return TaskStatus.video_generation.value, detail

    render = session.scalar(
        select(Render)
        .where(Render.task_id == task_id)
        .order_by(Render.created_at.desc())
        .limit(1)
    )
    if render is None:
        return TaskStatus.video_composition.value, detail
    detail["render_status"] = render.status
    detail["render_error"] = render.error
    phases = render.phases or {}

    if render.status == "succeeded":
        if phases.get("subtitles") not in ("succeeded", "skipped"):
            return TaskStatus.subtitle_generation.value, detail
        published = session.scalar(
            select(PublishRun)
            .join(Render, PublishRun.render_id == Render.id)
            .where(Render.task_id == task_id, PublishRun.status == "succeeded")
            .limit(1)
        )
        return (TaskStatus.completed.value if published is not None else TaskStatus.publish.value), detail

    if render.status in ("queued", "running"):
        stage = (
            TaskStatus.subtitle_generation.value
            if phases.get("composition") == "succeeded"
            else TaskStatus.video_composition.value
        )
        return stage, detail

    # failed / cancelled：按阶段标记回退到已到达的阶段
    if phases.get("subtitles") == "succeeded":
        return TaskStatus.publish.value, detail
    if phases.get("composition") == "succeeded":
        return TaskStatus.subtitle_generation.value, detail
    return TaskStatus.video_composition.value, detail


def refresh_task_status(session: Session, task_id: str | None) -> None:
    """把派生阶段写回 task.status（处理器完成、工作台变更后调用）。"""
    if task_id is None:
        return
    task = session.get(Task, task_id)
    if task is None:
        return
    stage, _detail = task_stage_detail(session, task_id)
    task.status = stage


# ---------- 运行提交 ----------


def submit_run(session: Session, task: Task | None, kind: str, input_snapshot: dict) -> tuple[WorkflowRun, Job]:
    """同一事务内创建 WorkflowRun + StepRun + Job（技术方案 7.2）。"""
    from .jobs_registry import get_handler

    # 提交前校验处理器已注册，避免产生无法执行的任务
    try:
        get_handler(kind)
    except KeyError:
        raise HTTPException(
            status_code=422,
            detail={"code": "unknown_job_kind", "message": f"未注册的任务类型: {kind}"},
        ) from None

    run = WorkflowRun(task_id=task.id if task else None, kind=kind, status=RunStatus.queued.value, input_snapshot=input_snapshot)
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
        task_id=task.id if task else None,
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
        if job.kind in ("media_import", "douyin_import"):
            from .domain import ImportRecord
            record = session.get(ImportRecord, job.payload.get("import_id"))
            if record:
                record.status = "cancelled"
        from .domain import utcnow

        job.finished_at = utcnow()
    return job
