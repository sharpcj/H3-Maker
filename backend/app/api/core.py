"""核心路由：健康检查、项目、运行、任务。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import schemas, services
from ..config import Settings
from ..db import Database
from ..domain import (
    AnalysisRevision,
    Job,
    JobStatus,
    LyricsRevision,
    Project,
    PublishRun,
    Render,
    ShotOutput,
    StoryboardRevision,
    WorkflowRun,
)
from ..jobs_registry import registered_kinds

router = APIRouter()


def get_session(request: Request):
    """每请求一个会话：成功提交，异常回滚（业务服务内部不自行提交）。"""
    db: Database = request.app.state.db
    session = db.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# scope="function"：会话在端点返回后立即提交（早于响应发送给客户端），
# 避免“响应已到达但数据未提交”的竞态（FastAPI 0.168 依赖退出时序）。
SessionDep = Depends(get_session, scope="function")


# ---------- 健康检查 ----------


@router.get("/health", response_model=schemas.HealthOut, tags=["system"])
def health(request: Request):
    db: Database = request.app.state.db
    settings: Settings = request.app.state.settings
    try:
        with db.session() as session:
            session.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception as exc:  # 健康检查必须如实反映故障
        db_status = f"error: {exc}"
    return schemas.HealthOut(
        status="ok" if db_status == "ok" else "degraded",
        app=settings.app_name,
        version="0.1.0",
        db=db_status,
        worker_kinds=registered_kinds(),
    )


# ---------- 项目 ----------


@router.get("/projects", response_model=schemas.ProjectPage, tags=["projects"])
def list_projects(
    session: Session = SessionDep,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
):
    result = services.list_projects(session, page, page_size, status)
    return schemas.ProjectPage(
        items=[_project_out(p) for p in result.items],
        meta=schemas.PageMeta(total=result.total, page=page, page_size=page_size),
    )


@router.post("/projects", response_model=schemas.ProjectOut, status_code=201, tags=["projects"])
def create_project(body: schemas.ProjectCreate, session: Session = SessionDep):
    project = services.create_project(session, body.name, body.goal)
    return _project_out(project)


@router.get("/projects/{project_id}", response_model=schemas.ProjectOut, tags=["projects"])
def get_project(project_id: str, session: Session = SessionDep):
    return _project_out(services.get_project_or_404(session, project_id))


@router.patch("/projects/{project_id}", response_model=schemas.ProjectOut, tags=["projects"])
def update_project(project_id: str, body: schemas.ProjectUpdate, session: Session = SessionDep):
    project = services.get_project_or_404(session, project_id)
    updated = services.update_project(
        session, project,
        revision=body.revision, name=body.name, goal=body.goal, status=body.status,
    )
    return _project_out(updated)


# ---------- 运行 ----------


@router.post(
    "/projects/{project_id}/runs",
    response_model=schemas.RunAccepted,
    status_code=202,
    tags=["projects"],
)
def submit_run(project_id: str, body: schemas.RunSubmit, session: Session = SessionDep):
    """提交一次运行（M0 仅支持 mock_generation）。同一事务内创建 run 与 job。"""
    project = services.get_project_or_404(session, project_id)
    run, job = services.submit_run(session, project, body.kind, body.input)
    return schemas.RunAccepted(run_id=run.id, job_id=job.id, status=job.status)


@router.get("/runs/{run_id}", response_model=schemas.RunOut, tags=["projects"])
def get_run(run_id: str, session: Session = SessionDep):
    run = session.get(WorkflowRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "运行不存在"})
    return schemas.RunOut(
        id=run.id,
        project_id=run.project_id,
        kind=run.kind,
        status=run.status,
        input_snapshot=run.input_snapshot,
        created_at=run.created_at,
        finished_at=run.finished_at,
        steps=[
            schemas.StepRunOut(
                id=s.id, seq=s.seq, name=s.name, status=s.status,
                output=s.output, error=s.error, started_at=s.started_at, finished_at=s.finished_at,
            )
            for s in run.steps
        ],
        jobs=[_job_out(j) for j in run.jobs],
    )


# ---------- 任务 ----------


@router.get("/jobs", response_model=schemas.JobPage, tags=["jobs"])
def list_jobs(
    session: Session = SessionDep,
    project_id: str | None = None,
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    stmt = select(Job).order_by(Job.created_at.desc())
    if project_id:
        stmt = stmt.where(Job.project_id == project_id)
    if status:
        if status not in {s.value for s in JobStatus}:
            raise HTTPException(status_code=422, detail={"code": "invalid_status", "message": "无效的任务状态"})
        stmt = stmt.where(Job.status == status)
    items, total = services.paginate_query(session, stmt, page, page_size)
    return schemas.JobPage(
        items=[_job_out(j) for j in items],
        meta=schemas.PageMeta(total=total, page=page, page_size=page_size),
    )


@router.get("/jobs/{job_id}", response_model=schemas.JobOut, tags=["jobs"])
def get_job(job_id: str, session: Session = SessionDep):
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "任务不存在"})
    return _job_out(job)


@router.post("/jobs/{job_id}/cancel", response_model=schemas.JobOut, status_code=202, tags=["jobs"])
def cancel_job(job_id: str, session: Session = SessionDep):
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "任务不存在"})
    return _job_out(services.cancel_job(session, job))


# ---------- 视频生成任务（任务中心视图） ----------

# 任务 = 视频生成；状态 = 生成流水线的各个阶段
VIDEO_TASK_STAGES = [
    "audio_analysis",
    "shot_breakdown",
    "video_generation",
    "video_composition",
    "subtitle_generation",
    "publish",
    "completed",
]


def _video_task_stage(session: Session, project_id: str) -> tuple[str, dict]:
    """从持久化产物派生视频生成任务的当前阶段（第一个未完成的阶段）。"""
    analysis = session.scalar(
        select(AnalysisRevision)
        .where(AnalysisRevision.project_id == project_id)
        .order_by(AnalysisRevision.created_at.desc())
        .limit(1)
    )
    lyrics = session.scalar(
        select(LyricsRevision)
        .where(LyricsRevision.project_id == project_id)
        .limit(1)
    )
    # 歌曲分析可跳过（如纯音乐直接贴歌词）：已有歌词或分镜即视为已过该阶段
    if analysis is None and lyrics is None:
        return "audio_analysis", {}

    storyboard = session.scalar(
        select(StoryboardRevision)
        .where(StoryboardRevision.project_id == project_id)
        .order_by(StoryboardRevision.created_at.desc())
        .limit(1)
    )
    if storyboard is None:
        return "shot_breakdown", {}

    shots = list(storyboard.shots)
    outputs_by_shot: dict[str, list] = {}
    shot_ids = [shot.id for shot in shots]
    if shot_ids:
        for output in session.execute(
            select(ShotOutput).where(ShotOutput.shot_id.in_(shot_ids))
        ).scalars():
            outputs_by_shot.setdefault(output.shot_id, []).append(output)
    selected = sum(
        1 for shot in shots
        if any(output.is_selected for output in outputs_by_shot.get(shot.id, []))
    )
    if not shots or selected < len(shots):
        return "video_generation", {"shots": len(shots), "selected": selected}

    render = session.scalar(
        select(Render)
        .where(Render.project_id == project_id)
        .order_by(Render.created_at.desc())
        .limit(1)
    )
    detail: dict = {"shots": len(shots), "selected": selected}
    if render is None:
        return "video_composition", detail
    detail["render_status"] = render.status
    detail["render_error"] = render.error
    phases = render.phases or {}

    if render.status == "succeeded":
        if phases.get("subtitles") not in ("succeeded", "skipped"):
            return "subtitle_generation", detail
        published = session.scalar(
            select(PublishRun)
            .join(Render, PublishRun.render_id == Render.id)
            .where(Render.project_id == project_id, PublishRun.status == "succeeded")
            .limit(1)
        )
        return ("completed" if published is not None else "publish"), detail

    if render.status in ("queued", "running"):
        stage = "subtitle_generation" if phases.get("composition") == "succeeded" else "video_composition"
        return stage, detail

    # failed / cancelled：按阶段标记回退到已到达的阶段
    if phases.get("subtitles") == "succeeded":
        return "publish", detail
    if phases.get("composition") == "succeeded":
        return "subtitle_generation", detail
    return "video_composition", detail


@router.get("/video-tasks", tags=["system"])
def list_video_tasks(session: Session = SessionDep):
    """任务中心：每个项目一条视频生成任务，状态为生成流水线阶段。"""
    projects = session.execute(select(Project).order_by(Project.created_at.desc())).scalars().all()
    items = []
    for project in projects:
        stage, detail = _video_task_stage(session, project.id)
        items.append(
            {
                "project_id": project.id,
                "project_name": project.name,
                "project_status": project.status,
                "stage": stage,
                "updated_at": project.updated_at,
                **detail,
            }
        )
    return {"items": items, "stages": VIDEO_TASK_STAGES}


# ---------- 序列化 ----------


def _project_out(p) -> schemas.ProjectOut:
    return schemas.ProjectOut(
        id=p.id, name=p.name, goal=p.goal, status=p.status,
        revision=p.revision, created_at=p.created_at, updated_at=p.updated_at,
    )


def _job_out(j: Job) -> schemas.JobOut:
    return schemas.JobOut(
        id=j.id, kind=j.kind, project_id=j.project_id, run_id=j.run_id,
        status=j.status, attempt=j.attempt, cancel_requested=j.cancel_requested,
        error=j.error, created_at=j.created_at, started_at=j.started_at, finished_at=j.finished_at,
    )
