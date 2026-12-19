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
    Character,
    CharacterImage,
    Job,
    JobStatus,
    Project,
    Task,
    WorkflowRun,
)
from ..jobs_registry import registered_kinds
from ..providers import Capability, ProviderError, build_provider, get_provider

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
    from ..domain import resolve_pipeline

    pipeline_kind, pipeline_stages = resolve_pipeline(
        task.duration_seconds, task.reference_audio_asset_id
    )
    out = {
        "id": task.id,
        "project_id": task.project_id,
        "name": task.name,
        "status": task.status,
        "pipeline_kind": pipeline_kind.value,
        "pipeline_stages": pipeline_stages,
        "reference_image_ids": task.reference_image_ids,
        "reference_audio_asset_id": task.reference_audio_asset_id,
        "reference_video_asset_ids": task.reference_video_asset_ids,
        "brief": task.brief,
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
def create_task(
    project_id: str, body: schemas.TaskCreate, request: Request, session: Session = SessionDep
):
    """项目下新建视频制作任务。"""
    project = services.get_project_or_404(session, project_id)
    task = services.create_task(session, project, body)
    if body.subtitle_style is not None:
        import json as _json

        style_path = request.app.state.settings.data_dir / "task_subtitle_styles.json"
        store: dict = {}
        if style_path.is_file():
            try:
                store = _json.loads(style_path.read_text(encoding="utf-8"))
            except Exception:
                store = {}
        store[task.id] = body.subtitle_style
        style_path.parent.mkdir(parents=True, exist_ok=True)
        style_path.write_text(_json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    return _task_out(task, project.name)


@router.post("/tasks/{task_id}/direct-generate", status_code=202, tags=["tasks"])
def enqueue_direct_video_generation(task_id: str, session: Session = SessionDep):
    """将短视频直出任务提交到持久化后台队列，由 Worker 自动切换 Tela 模式并生成。"""
    from ..domain import Job, JobStatus

    task = services.get_task_or_404(session, task_id)
    job = Job(
        kind="direct_video_generation",
        status=JobStatus.queued.value,
        payload={"task_id": task.id, "mode": task.model},
        task_id=task.id,
    )
    session.add(job)
    session.flush()
    return {"job_id": job.id, "task_id": task.id, "status": job.status}


@router.delete("/tasks/{task_id}", status_code=204, tags=["tasks"])
def delete_task(task_id: str, request: Request, session: Session = SessionDep):
    """删除单个任务及其关联的流水线数据与生成产物。"""
    task = services.get_task_or_404(session, task_id)
    storage_root = request.app.state.settings.data_dir
    services.delete_task(session, storage_root, task)


# ---------- 任务队列全局控制（持久化） ----------


def _queue_state_path(request: Request):
    return request.app.state.settings.data_dir / "queue_state.json"


def _load_queue_running(request: Request) -> bool:
    import json as _json

    path = _queue_state_path(request)
    if path.is_file():
        try:
            return bool(_json.loads(path.read_text(encoding="utf-8")).get("running", False))
        except Exception:
            pass
    return False


def _save_queue_running(request: Request, running: bool) -> None:
    import json as _json

    path = _queue_state_path(request)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_json.dumps({"running": running}, indent=2), encoding="utf-8")


def _compute_queue_status(session: Session, request: Request) -> dict:
    from ..domain import Job, JobStatus, TaskStatus

    tasks = session.execute(select(Task).order_by(Task.created_at.asc())).scalars().all()
    active_jobs = session.execute(
        select(Job).where(
            Job.status.in_([
                JobStatus.queued.value,
                JobStatus.running.value,
                JobStatus.waiting_external.value,
            ])
        )
    ).scalars().all()
    failed_jobs = session.execute(
        select(Job).where(Job.status == JobStatus.failed.value)
    ).scalars().all()

    active_task_ids = {j.task_id for j in active_jobs if j.task_id}
    failed_task_ids = {j.task_id for j in failed_jobs if j.task_id}

    task_states: dict[str, str] = {}
    counts = {"pending": 0, "running": 0, "completed": 0, "failed": 0}
    for task in tasks:
        if task.status in (TaskStatus.completed.value, TaskStatus.publish.value):
            st = "completed"
        elif task.id in active_task_ids:
            st = "running"
        elif task.id in failed_task_ids:
            st = "failed"
        else:
            st = "pending"
        task_states[task.id] = st
        counts[st] += 1

    flag_running = _load_queue_running(request)
    if counts["running"] > 0:
        queue_status = "running"
    elif len(tasks) > 0 and counts["completed"] == len(tasks):
        queue_status = "completed"
        if flag_running:
            _save_queue_running(request, False)
    elif len(tasks) == 0:
        queue_status = "completed"
    else:
        queue_status = "idle"
        if flag_running:
            _save_queue_running(request, False)

    return {
        "status": queue_status,
        "running": queue_status == "running",
        "counts": counts,
        "task_states": task_states,
    }


@router.get("/queue/status", tags=["tasks"])
def get_queue_status(request: Request, session: Session = SessionDep):
    """获取任务队列整体状态与每个任务的队列状态。"""
    return _compute_queue_status(session, request)


@router.post("/queue/start", tags=["tasks"])
def start_queue(request: Request, session: Session = SessionDep):
    """启动任务队列：按每条任务当前所处阶段，通过统一流水线协议断点续跑并全自动推进。"""
    from ..domain import Job, JobStatus, TaskStatus
    from ..pipeline import enqueue_current_stage_job

    _save_queue_running(request, True)
    tasks = session.execute(select(Task).order_by(Task.created_at.asc())).scalars().all()
    active_jobs = session.execute(
        select(Job).where(
            Job.status.in_([
                JobStatus.queued.value,
                JobStatus.running.value,
                JobStatus.waiting_external.value,
            ])
        )
    ).scalars().all()
    active_task_ids = {j.task_id for j in active_jobs if j.task_id}

    enqueued = 0
    for task in tasks:
        if (
            task.status in (TaskStatus.completed.value, TaskStatus.publish.value)
            or task.id in active_task_ids
        ):
            continue
        job = enqueue_current_stage_job(session, task)
        if job is not None:
            enqueued += 1

    session.flush()
    res = _compute_queue_status(session, request)
    res["enqueued"] = enqueued
    return res


@router.post("/queue/stop", tags=["tasks"])
def stop_queue(request: Request, session: Session = SessionDep):
    """停止任务队列：取消排队中的作业，并向执行中的作业发送取消标记。"""
    from ..domain import Job, JobStatus

    _save_queue_running(request, False)
    active_jobs = session.execute(
        select(Job).where(
            Job.status.in_([
                JobStatus.queued.value,
                JobStatus.running.value,
                JobStatus.waiting_external.value,
            ])
        )
    ).scalars().all()
    for job in active_jobs:
        if job.status == JobStatus.queued.value:
            job.status = JobStatus.cancelled.value
        else:
            job.cancel_requested = True
    session.flush()
    return _compute_queue_status(session, request)


def _call_configured_llm_for_prompt(
    request: Request, brief: str, mode: str, references: list[dict]
) -> str | None:
    """若设置页已配置大模型地址（data/llm_config.json），则调用其 OpenAI 兼容接口生成提示词。"""
    import json as _json
    import urllib.request as _urllib_request

    from .settings import _read_llm_config

    cfg = _read_llm_config(request)
    base_url = cfg.get("base_url", "").rstrip("/")
    if not base_url:
        return None

    api_key = cfg.get("api_key", "")
    model = cfg.get("model", "")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    # 未填默认模型时，自动从 /models 拉取第一个可用模型 ID
    if not model:
        try:
            req_models = _urllib_request.Request(f"{base_url}/models", headers=headers, method="GET")
            with _urllib_request.urlopen(req_models, timeout=5) as resp:
                data = _json.loads(resp.read().decode("utf-8"))
                items = data.get("data") or []
                if items and isinstance(items[0], dict) and items[0].get("id"):
                    model = str(items[0]["id"])
        except Exception:
            pass
    if not model:
        model = "default"

    ref_lines = []
    for ref in references:
        rtype = ref.get("type")
        rname = ref.get("name", "")
        if rtype == "image":
            ref_lines.append(f"- 参考图：{rname}")
        elif rtype == "audio":
            ref_lines.append(f"- 参考音频：{rname}")
        elif rtype == "video":
            ref_lines.append(f"- 参考视频：{rname}")
    ref_text = "\n".join(ref_lines) if ref_lines else "无"

    payload = {
        "model": model,
        "temperature": 0.7,
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是专业的 AI 视频提示词导演。请根据用户的创作要求、工作模式和参考素材，"
                    "直接输出一段可直接用于视频生成模型的高质量中文提示词（包含主体、动作、运镜、光线、氛围），"
                    "不要输出多余解释或 Markdown 标题。"
                ),
            },
            {
                "role": "user",
                "content": f"工作模式：{mode}\n参考素材：\n{ref_text}\n创作要求：{brief}",
            },
        ],
    }
    req = _urllib_request.Request(
        f"{base_url}/chat/completions",
        data=_json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with _urllib_request.urlopen(req, timeout=60) as resp:
            data = _json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            if choices:
                content = choices[0].get("message", {}).get("content", "")
                return str(content).strip()
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "llm_error", "message": f"调用大模型失败 ({base_url}): {exc}"},
        ) from exc
    return ""


@router.post("/tasks/prompt-generate", tags=["tasks"])
def generate_task_prompt(
    body: schemas.PromptGenerate, request: Request, session: Session = SessionDep
):
    """由大模型基于创作要求 + 所选模型 + 参考素材生成视频提示词。"""
    brief = body.brief.strip()
    if not brief:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_brief", "message": "请先填写创作要求"}
        )

    # 汇总参考素材描述（不传文件本体，只传名称/时长等元信息）
    references: list[dict] = []
    for image_id in body.reference_image_ids[:9]:
        image = session.get(CharacterImage, image_id)
        if image is None:
            continue
        character = session.get(Character, image.character_id)
        references.append({
            "type": "image",
            "name": character.name if character else "角色参考图",
            "primary": image.is_primary,
        })
    audio = session.get(Asset, body.reference_audio_asset_id) if body.reference_audio_asset_id else None
    if audio is not None:
        references.append({
            "type": "audio",
            "name": audio.original_name,
            "duration_ms": (audio.media_info or {}).get("duration_ms"),
        })
    for video_id in body.reference_video_asset_ids[:3]:
        video = session.get(Asset, video_id)
        if video is not None:
            references.append({
                "type": "video",
                "name": video.original_name,
                "duration_ms": (video.media_info or {}).get("duration_ms"),
            })

    # 优先使用设置页配置的真实大模型（如本地 Strata Qwen4）
    real_prompt = _call_configured_llm_for_prompt(request, brief, body.model, references)
    if real_prompt is not None:
        if not real_prompt:
            raise HTTPException(
                status_code=502, detail={"code": "llm_error", "message": "大模型未返回提示词"}
            )
        return {"prompt": real_prompt}

    try:
        llm_config = get_provider(session, Capability.llm, body.provider_config_id)
        llm = build_provider(llm_config)
        result = llm.complete({
            "task": "prompt_generate",
            "brief": brief,
            "model": body.model,
            "references": references,
        })
    except ProviderError as exc:
        raise HTTPException(
            status_code=502, detail={"code": "llm_error", "message": str(exc)}
        ) from exc

    prompt = str(result.get("prompt") or "").strip()
    if not prompt:
        raise HTTPException(
            status_code=502, detail={"code": "llm_error", "message": "大模型未返回提示词"}
        )
    return {"prompt": prompt}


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
        error=j.error, output=(j.payload or {}).get("result"),
        created_at=j.created_at, started_at=j.started_at, finished_at=j.finished_at,
    )
