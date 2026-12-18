"""核心路由：健康检查、项目、运行、任务。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import schemas, services
from ..config import Settings
from ..db import Database
from ..domain import (
    Asset,
    Job,
    JobStatus,
    Project,
    Task,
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
):
    result = services.list_projects(session, page, page_size)
    return schemas.ProjectPage(
        items=[_project_out(p) for p in result.items],
        meta=schemas.PageMeta(total=result.total, page=page, page_size=page_size),
    )


@router.post("/projects", response_model=schemas.ProjectOut, status_code=201, tags=["projects"])
def create_project(body: schemas.ProjectCreate, session: Session = SessionDep):
    # 封面必须来自图片素材（角色参考图）
    asset = session.get(Asset, body.cover_asset_id)
    if asset is None or asset.kind != "image":
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_cover", "message": "封面必须从图片素材中选择一张图片"},
        )
    project = services.create_project(session, body.name, body.description, body.cover_asset_id)
    return _project_out(project)


@router.get("/projects/{project_id}", response_model=schemas.ProjectOut, tags=["projects"])
def get_project(project_id: str, session: Session = SessionDep):
    return _project_out(services.get_project_or_404(session, project_id))


@router.patch("/projects/{project_id}", response_model=schemas.ProjectOut, tags=["projects"])
def update_project(project_id: str, body: schemas.ProjectUpdate, session: Session = SessionDep):
    project = services.get_project_or_404(session, project_id)
    if body.cover_asset_id is not None:
        # 与创建一致：封面必须来自图片素材
        asset = session.get(Asset, body.cover_asset_id)
        if asset is None or asset.kind != "image":
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_cover", "message": "封面必须从图片素材中选择一张图片"},
            )
    updated = services.update_project(
        session, project,
        revision=body.revision, name=body.name, description=body.description,
        cover_asset_id=body.cover_asset_id,
    )
    return _project_out(updated)


@router.delete("/projects/{project_id}", status_code=204, tags=["projects"])
def remove_project(project_id: str, request: Request, session: Session = SessionDep):
    """删除项目及其下全部任务与生成产物。"""
    project = services.get_project_or_404(session, project_id)
    settings: Settings = request.app.state.settings
    services.delete_project(session, settings.data_dir, project)


# ---------- 运行 ----------


@router.post(
    "/projects/{project_id}/runs",
    response_model=schemas.RunAccepted,
    status_code=202,
    tags=["projects"],
)
def submit_run(project_id: str, body: schemas.RunSubmit, session: Session = SessionDep):
    """提交一次运行（M0 骨架仅支持 mock_generation）。同一事务内创建 run 与 job。"""
    services.get_project_or_404(session, project_id)
    run, job = services.submit_run(session, None, body.kind, body.input)
    return schemas.RunAccepted(run_id=run.id, job_id=job.id, status=job.status)


@router.get("/runs/{run_id}", response_model=schemas.RunOut, tags=["projects"])
def get_run(run_id: str, session: Session = SessionDep):
    run = session.get(WorkflowRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "运行不存在"})
    return schemas.RunOut(
        id=run.id,
        task_id=run.task_id,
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
    task_id: str | None = None,
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    stmt = select(Job).order_by(Job.created_at.desc())
    if task_id:
        stmt = stmt.where(Job.task_id == task_id)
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


# ---------- 任务（视频制作任务 = 任务中心视图） ----------

# 任务状态 = 生成流水线的各个阶段
TASK_STAGES = [s.value for s in services.TaskStatus]


def _task_out(task, project_name: str | None = None, detail: dict | None = None) -> dict:
    out = {
        "id": task.id,
        "project_id": task.project_id,
        "name": task.name,
        "status": task.status,
        "reference_image_ids": task.reference_image_ids,
        "reference_audio_asset_id": task.reference_audio_asset_id,
        "reference_video_asset_ids": task.reference_video_asset_ids,
        "prompt": task.prompt,
        "model": task.model,
        "resolution": task.resolution,
        "aspect_ratio": task.aspect_ratio,
        "duration_seconds": task.duration_seconds,
        "iteration_steps": task.iteration_steps,
        "watermark": task.watermark,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }
    if project_name is not None:
        out["project_name"] = project_name
    if detail:
        out.update(detail)
    return out


@router.post("/projects/{project_id}/tasks", status_code=201, tags=["tasks"])
def create_task(project_id: str, body: schemas.TaskCreate, session: Session = SessionDep):
    """项目下新建视频制作任务。"""
    project = services.get_project_or_404(session, project_id)
    task = services.create_task(session, project, body)
    return _task_out(task, project.name)


@router.get("/projects/{project_id}/tasks", tags=["tasks"])
def list_project_tasks(project_id: str, session: Session = SessionDep):
    services.get_project_or_404(session, project_id)
    rows = session.execute(
        select(Task).where(Task.project_id == project_id).order_by(Task.created_at.desc())
    ).scalars().all()
    return [_task_out(t) for t in rows]


@router.get("/tasks", tags=["tasks"])
def list_tasks(
    session: Session = SessionDep,
    project_id: str | None = None,
    status: str | None = None,
):
    """任务中心：全部视频制作任务，状态为流水线阶段。"""
    stmt = select(Task).order_by(Task.created_at.desc())
    if project_id:
        stmt = stmt.where(Task.project_id == project_id)
    if status:
        if status not in {s.value for s in services.TaskStatus}:
            raise HTTPException(status_code=422, detail={"code": "invalid_status", "message": "无效的任务状态"})
        stmt = stmt.where(Task.status == status)
    rows = session.execute(stmt).scalars().all()
    projects = {p.id: p for p in session.execute(select(Project)).scalars()}
    items = []
    for task in rows:
        project = projects.get(task.project_id)
        _stage, detail = services.task_stage_detail(session, task.id)
        items.append(
            _task_out(task, project_name=project.name if project else None, detail=detail)
        )
    return {"items": items, "stages": TASK_STAGES}


@router.get("/tasks/{task_id}", tags=["tasks"])
def get_task(task_id: str, session: Session = SessionDep):
    task = services.get_task_or_404(session, task_id)
    project = session.get(Project, task.project_id)
    return _task_out(task, project.name if project else None)


@router.patch("/tasks/{task_id}", tags=["tasks"])
def update_task(task_id: str, body: schemas.TaskUpdate, session: Session = SessionDep):
    task = services.get_task_or_404(session, task_id)
    for field in body.model_fields:
        value = getattr(body, field)
        if value is not None:
            setattr(task, field, value)
    session.flush()
    project = session.get(Project, task.project_id)
    return _task_out(task, project.name if project else None)


@router.post("/tasks/{task_id}/cancel", status_code=202, tags=["tasks"])
def cancel_task(task_id: str, session: Session = SessionDep):
    """取消任务下所有未终态的底层任务。"""
    services.get_task_or_404(session, task_id)
    jobs = session.execute(
        select(Job).where(
            Job.task_id == task_id,
            Job.status.in_(
                [JobStatus.queued.value, JobStatus.running.value, JobStatus.waiting_external.value]
            ),
        )
    ).scalars().all()
    for job in jobs:
        services.cancel_job(session, job)
    return {"ok": True, "cancelled": len(jobs)}


# ---------- 序列化 ----------


def _project_out(p) -> schemas.ProjectOut:
    return schemas.ProjectOut(
        id=p.id, name=p.name, description=p.description, cover_asset_id=p.cover_asset_id,
        revision=p.revision, created_at=p.created_at, updated_at=p.updated_at,
    )


def _job_out(j: Job) -> schemas.JobOut:
    return schemas.JobOut(
        id=j.id, kind=j.kind, task_id=j.task_id, run_id=j.run_id,
        status=j.status, attempt=j.attempt, cancel_requested=j.cancel_requested,
        error=j.error, created_at=j.created_at, started_at=j.started_at, finished_at=j.finished_at,
    )
