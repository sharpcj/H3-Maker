"""项目工作台路由：输入、歌曲/歌词、分镜、镜头、合成、检查、发布。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..db import Database
from ..domain import (
    AnalysisRevision,
    CheckReport,
    CompositionRevision,
    Job,
    JobStatus,
    LyricsRevision,
    Project,
    ProjectInput,
    PromptRevision,
    PublishRun,
    Render,
    Shot,
    ShotOutput,
    StoryboardRevision,
)

router = APIRouter()


def get_session(request: Request):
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


def _404(message: str) -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "not_found", "message": message})


def _409(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


def _project(session: Session, project_id: str) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise _404("项目不存在")
    return project


def _latest_input(session: Session, project_id: str) -> ProjectInput | None:
    return session.scalar(
        select(ProjectInput).where(ProjectInput.project_id == project_id)
        .order_by(ProjectInput.revision.desc()).limit(1)
    )


def _submit_job(session: Session, kind: str, payload: dict, project_id: str | None) -> Job:
    job = Job(kind=kind, status=JobStatus.queued.value, payload=payload, project_id=project_id)
    session.add(job)
    session.flush()
    return job


def _revision_conflict(current: int) -> HTTPException:
    return _409("revision_conflict", f"版本冲突：当前 revision={current}")


def _lock(row, expected: int) -> None:
    if row.revision != expected:
        raise _revision_conflict(row.revision)


# ---------- 输入 ----------


@router.get("/projects/{project_id}/input", tags=["workbench"])
def get_project_input(project_id: str, session: Session = SessionDep):
    project = _project(session, project_id)
    row = _latest_input(session, project.id)
    if row is None:
        return None
    return _input_out(row)


@router.put("/projects/{project_id}/input", status_code=201, tags=["workbench"])
def save_project_input(project_id: str, body: schemas.ProjectInputUpdate, session: Session = SessionDep):
    """保存输入即创建新版本（输入版本可追踪，PRD 6.3）。"""
    project = _project(session, project_id)
    current = _latest_input(session, project.id)
    row = ProjectInput(
        project_id=project.id,
        character_id=body.character_id,
        character_image_id=body.character_image_id,
        main_audio_asset_id=body.main_audio_asset_id,
        extra_asset_ids=body.extra_asset_ids or [],
        description=body.description or "",
    )
    if current is not None:
        row.revision = current.revision + 1
    session.add(row)
    session.flush()
    return _input_out(row)


def _input_out(row: ProjectInput) -> dict:
    return {
        "id": row.id, "project_id": row.project_id, "character_id": row.character_id,
        "character_image_id": row.character_image_id, "main_audio_asset_id": row.main_audio_asset_id,
        "extra_asset_ids": row.extra_asset_ids, "description": row.description,
        "revision": row.revision, "created_at": row.created_at,
    }


# ---------- 歌曲分析与歌词 ----------


@router.post("/projects/{project_id}/analysis", status_code=202, tags=["workbench"])
def start_analysis(project_id: str, request: Request, session: Session = SessionDep):
    _project(session, project_id)
    job = _submit_job(session, "song_analysis", {}, project_id)
    return {"job_id": job.id, "status": job.status}


@router.get("/projects/{project_id}/analysis-revisions", tags=["workbench"])
def list_analysis(project_id: str, session: Session = SessionDep):
    _project(session, project_id)
    rows = session.execute(
        select(AnalysisRevision).where(AnalysisRevision.project_id == project_id)
        .order_by(AnalysisRevision.created_at.desc())
    ).scalars().all()
    return [
        {"id": r.id, "result": r.result, "provider_config_snapshot": r.provider_config_snapshot, "created_at": r.created_at}
        for r in rows
    ]


@router.post("/projects/{project_id}/lyrics", status_code=202, tags=["workbench"])
def start_lyrics(project_id: str, body: schemas.LyricsCreate, session: Session = SessionDep):
    _project(session, project_id)
    job = _submit_job(
        session, "lyrics_transcribe",
        {"text": body.text, "word_level": body.word_level, "provider_config_id": body.provider_config_id},
        project_id,
    )
    return {"job_id": job.id, "status": job.status}


@router.get("/projects/{project_id}/lyrics-revisions", tags=["workbench"])
def list_lyrics(project_id: str, session: Session = SessionDep):
    _project(session, project_id)
    rows = session.execute(
        select(LyricsRevision).where(LyricsRevision.project_id == project_id)
        .order_by(LyricsRevision.created_at.desc())
    ).scalars().all()
    return [
        {
            "id": r.id, "kind": r.kind, "text": r.text, "lines": r.lines,
            "alignment_precision": r.alignment_precision, "source": r.source,
            "based_on_revision_id": r.based_on_revision_id, "revision": r.revision,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/projects/{project_id}/lyrics-revisions/{revision_id}/revise", status_code=201, tags=["workbench"])
def revise_lyrics(project_id: str, revision_id: str, body: schemas.LyricsRevise, session: Session = SessionDep):
    """人工修订创建新版本，不覆盖识别/对齐结果（PRD 6.4）。"""
    base = session.get(LyricsRevision, revision_id)
    if base is None or base.project_id != project_id:
        raise _404("歌词版本不存在")
    new = LyricsRevision(
        project_id=project_id,
        kind="manual",
        text=body.text if body.text is not None else base.text,
        lines=body.lines if body.lines is not None else base.lines,
        alignment_precision=body.alignment_precision or base.alignment_precision,
        source="manual_edit",
        based_on_revision_id=base.id,
    )
    session.add(new)
    session.flush()
    return {"id": new.id, "kind": new.kind, "revision": new.revision, "created_at": new.created_at}


# ---------- 分镜与镜头 ----------


@router.post("/projects/{project_id}/storyboard", status_code=202, tags=["workbench"])
def start_storyboard(project_id: str, session: Session = SessionDep):
    _project(session, project_id)
    job = _submit_job(session, "storyboard_generation", {}, project_id)
    return {"job_id": job.id, "status": job.status}


@router.get("/projects/{project_id}/storyboard-revisions", tags=["workbench"])
def list_storyboards(project_id: str, session: Session = SessionDep):
    _project(session, project_id)
    rows = session.execute(
        select(StoryboardRevision).where(StoryboardRevision.project_id == project_id)
        .order_by(StoryboardRevision.created_at.desc())
    ).scalars().all()
    return [
        {
            "id": r.id, "status": r.status, "note": r.note, "revision": r.revision,
            "created_at": r.created_at,
            "shots": [_shot_out(s, session) for s in r.shots],
        }
        for r in rows
    ]


@router.patch("/storyboard-revisions/{revision_id}", tags=["workbench"])
def patch_storyboard(revision_id: str, body: schemas.StoryboardPatch, session: Session = SessionDep):
    row = session.get(StoryboardRevision, revision_id)
    if row is None:
        raise _404("分镜不存在")
    _lock(row, body.revision)
    if body.status is not None:
        row.status = body.status
    if body.note is not None:
        row.note = body.note
    row.revision += 1
    return {"id": row.id, "status": row.status, "revision": row.revision}


def _shot_out(shot: Shot, session: Session) -> dict:
    prompt = session.scalar(
        select(PromptRevision).where(PromptRevision.shot_id == shot.id)
        .order_by(PromptRevision.revision.desc()).limit(1)
    )
    outputs = session.execute(
        select(ShotOutput).where(ShotOutput.shot_id == shot.id).order_by(ShotOutput.created_at.desc())
    ).scalars().all()
    return {
        "id": shot.id, "seq": shot.seq, "start_ms": shot.start_ms, "end_ms": shot.end_ms,
        "target_duration_ms": shot.target_duration_ms, "scene": shot.scene, "character": shot.character,
        "action": shot.action, "camera": shot.camera, "emotion": shot.emotion,
        "asset_refs": shot.asset_refs, "transition": shot.transition, "revision": shot.revision,
        "prompt": (
            {"id": prompt.id, "internal": prompt.internal, "final_request": prompt.final_request, "source": prompt.source, "revision": prompt.revision}
            if prompt else None
        ),
        "outputs": [
            {
                "id": o.id, "status": o.status, "is_selected": o.is_selected,
                "actual_info": o.actual_info, "video_asset_id": o.video_asset_id,
                "created_at": o.created_at,
            }
            for o in outputs
        ],
    }


@router.patch("/shots/{shot_id}", tags=["workbench"])
def patch_shot(shot_id: str, body: schemas.ShotUpdate, session: Session = SessionDep):
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise _404("镜头不存在")
    _lock(shot, body.revision)
    for field in ("seq", "start_ms", "end_ms", "target_duration_ms", "scene", "character", "action", "camera", "emotion", "transition"):
        value = getattr(body, field)
        if value is not None:
            setattr(shot, field, value)
    shot.revision += 1
    return _shot_out(shot, session)


@router.post("/shots/{shot_id}/generation-runs", status_code=202, tags=["workbench"])
def start_shot_generation(
    shot_id: str,
    provider_config_id: str | None = None,
    session: Session = SessionDep,
):
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise _404("镜头不存在")
    # 人工确认门禁前置到 API 层（处理器内仍保留二次校验）
    storyboard = session.get(StoryboardRevision, shot.storyboard_revision_id)
    if storyboard is None or storyboard.status != "confirmed":
        raise _409("storyboard_not_confirmed", "分镜尚未人工确认，不能生成镜头")
    project_id = storyboard.project_id
    job = _submit_job(
        session, "shot_generation",
        {"shot_id": shot.id, "provider_config_id": provider_config_id},
        project_id,
    )
    return {"job_id": job.id, "status": job.status}


@router.post("/shots/{shot_id}/prompt-revisions", status_code=201, tags=["workbench"])
def create_manual_prompt(shot_id: str, body: schemas.PromptCreate, session: Session = SessionDep):
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise _404("镜头不存在")
    latest = session.scalar(
        select(PromptRevision).where(PromptRevision.shot_id == shot.id)
        .order_by(PromptRevision.revision.desc()).limit(1)
    )
    prompt = PromptRevision(
        shot_id=shot.id,
        internal=latest.internal if latest else {},
        final_request=body.final_request,
        adapter_type=latest.adapter_type if latest else "",
        source="manual",
    )
    session.add(prompt)
    session.flush()
    return {"id": prompt.id, "source": prompt.source, "revision": prompt.revision}


@router.post("/shots/{shot_id}/outputs/{output_id}/select", tags=["workbench"])
def select_shot_output(shot_id: str, output_id: str, session: Session = SessionDep):
    """指定用于合成的镜头候选版本。"""
    output = session.get(ShotOutput, output_id)
    if output is None or output.shot_id != shot_id:
        raise _404("镜头输出不存在")
    if output.status != "succeeded":
        raise _409("not_succeeded", "仅成功的结果可选为合成版本")
    others = session.execute(
        select(ShotOutput).where(ShotOutput.shot_id == shot_id, ShotOutput.id != output_id)
    ).scalars().all()
    for other in others:
        other.is_selected = False
    output.is_selected = True
    return {"ok": True}


# ---------- 合成与渲染 ----------


@router.get("/projects/{project_id}/composition", tags=["workbench"])
def get_composition(project_id: str, session: Session = SessionDep):
    _project(session, project_id)
    row = session.scalar(
        select(CompositionRevision).where(CompositionRevision.project_id == project_id)
        .order_by(CompositionRevision.revision.desc()).limit(1)
    )
    if row is None:
        return None
    return _composition_out(row)


@router.post("/projects/{project_id}/composition-revisions", status_code=201, tags=["workbench"])
def create_composition(project_id: str, body: schemas.CompositionCreate, session: Session = SessionDep):
    project = _project(session, project_id)
    current = session.scalar(
        select(CompositionRevision).where(CompositionRevision.project_id == project.id)
        .order_by(CompositionRevision.revision.desc()).limit(1)
    )
    row = CompositionRevision(
        project_id=project.id,
        timeline=body.timeline,
        subtitle_style=body.subtitle_style,
        output_spec=body.output_spec,
    )
    if current is not None:
        row.revision = current.revision + 1
    session.add(row)
    session.flush()
    return _composition_out(row)


def _composition_out(row: CompositionRevision) -> dict:
    return {
        "id": row.id, "project_id": row.project_id, "timeline": row.timeline,
        "subtitle_style": row.subtitle_style, "output_spec": row.output_spec,
        "revision": row.revision, "created_at": row.created_at,
    }


@router.post("/projects/{project_id}/renders", status_code=202, tags=["workbench"])
def create_render(project_id: str, body: schemas.RenderCreate, session: Session = SessionDep):
    _project(session, project_id)
    composition = session.get(CompositionRevision, body.composition_revision_id)
    if composition is None or composition.project_id != project_id:
        raise _404("合成配置不存在")
    render = Render(
        project_id=project_id,
        composition_revision_id=composition.id,
        status="queued",
    )
    session.add(render)
    session.flush()
    job = _submit_job(
        session, "composition_render",
        {"composition_revision_id": composition.id, "render_id": render.id, "preview": body.preview, "preview_ms": body.preview_ms},
        project_id,
    )
    render.job_id = job.id
    return {"render_id": render.id, "job_id": job.id, "status": render.status}


@router.get("/projects/{project_id}/renders", tags=["workbench"])
def list_renders(project_id: str, session: Session = SessionDep):
    _project(session, project_id)
    rows = session.execute(
        select(Render).where(Render.project_id == project_id).order_by(Render.created_at.desc())
    ).scalars().all()
    return [
        {
            "id": r.id, "status": r.status, "duration_ms": r.duration_ms, "specs": r.specs,
            "video_asset_id": r.video_asset_id, "error": r.error,
            "composition_revision_id": r.composition_revision_id, "created_at": r.created_at,
        }
        for r in rows
    ]


# ---------- 检查 ----------


@router.post("/renders/{render_id}/checks", status_code=202, tags=["workbench"])
def start_auto_check(render_id: str, session: Session = SessionDep):
    render = session.get(Render, render_id)
    if render is None:
        raise _404("渲染记录不存在")
    job = _submit_job(session, "auto_check", {"render_id": render.id}, render.project_id)
    return {"job_id": job.id, "status": job.status}


@router.get("/renders/{render_id}/check-reports", tags=["workbench"])
def list_checks(render_id: str, session: Session = SessionDep):
    if session.get(Render, render_id) is None:
        raise _404("渲染记录不存在")
    rows = session.execute(
        select(CheckReport).where(CheckReport.render_id == render_id).order_by(CheckReport.created_at.desc())
    ).scalars().all()
    return [
        {
            "id": r.id, "kind": r.kind, "passed": r.passed, "items": r.items,
            "human_confirmed": r.human_confirmed, "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/renders/{render_id}/checks/manual", status_code=201, tags=["workbench"])
def create_manual_check(render_id: str, body: schemas.ManualCheckCreate, session: Session = SessionDep):
    render = session.get(Render, render_id)
    if render is None:
        raise _404("渲染记录不存在")
    report = CheckReport(
        render_id=render.id,
        kind="manual",
        passed=not any(item.get("level") == "block" for item in body.items),
        items=body.items,
        human_confirmed=body.human_confirmed,
    )
    session.add(report)
    session.flush()
    return {"id": report.id, "passed": report.passed, "human_confirmed": report.human_confirmed}


# ---------- 发布 ----------


@router.get("/publish-runs", tags=["publishing"])
def list_publish_runs(
    session: Session = SessionDep,
    render_id: str | None = None,
    account_id: str | None = None,
):
    stmt = select(PublishRun).order_by(PublishRun.created_at.desc())
    if render_id:
        stmt = stmt.where(PublishRun.render_id == render_id)
    if account_id:
        stmt = stmt.where(PublishRun.account_id == account_id)
    rows = session.execute(stmt).scalars().all()
    return [
        {
            "id": r.id, "account_id": r.account_id, "render_id": r.render_id, "title": r.title,
            "status": r.status, "platform_work_id": r.platform_work_id, "platform_url": r.platform_url,
            "output_summary": r.output_summary, "error": r.error,
            "created_at": r.created_at, "finished_at": r.finished_at,
        }
        for r in rows
    ]


@router.post("/renders/{render_id}/publish-runs", status_code=202, tags=["publishing"])
def create_publish_run(render_id: str, body: schemas.PublishCreate, session: Session = SessionDep):
    render = session.get(Render, render_id)
    if render is None:
        raise _404("渲染记录不存在")

    # 发布门禁：必要技术检查通过 + 人工确认（PRD 6.8/6.9）
    auto = session.scalar(
        select(CheckReport).where(CheckReport.render_id == render.id, CheckReport.kind == "auto")
        .order_by(CheckReport.created_at.desc()).limit(1)
    )
    if auto is None or not auto.passed:
        raise _409("check_not_passed", "尚未完成通过的自动检查，不能发布")
    manual = session.scalar(
        select(CheckReport).where(CheckReport.render_id == render.id, CheckReport.kind == "manual", CheckReport.human_confirmed.is_(True))
        .order_by(CheckReport.created_at.desc()).limit(1)
    )
    if manual is None:
        raise _409("not_human_confirmed", "成片尚未经过人工确认，不能发布")

    # 重复发布防护：相同成片+账号已有成功记录时提示
    duplicate = session.scalar(
        select(PublishRun).where(
            PublishRun.render_id == render.id,
            PublishRun.account_id == body.account_id,
            PublishRun.status == "succeeded",
        ).limit(1)
    )
    if duplicate is not None:
        raise _409("duplicate_publish", f"相同成片与账号已有成功发布记录（{duplicate.platform_work_id or duplicate.id}）")

    run = PublishRun(
        account_id=body.account_id,
        render_id=render.id,
        title=body.title,
        status="queued",
    )
    session.add(run)
    session.flush()
    job = _submit_job(session, "publish", {"publish_id": run.id}, render.project_id)
    run.job_id = job.id
    return {"publish_id": run.id, "job_id": job.id, "status": run.status}
