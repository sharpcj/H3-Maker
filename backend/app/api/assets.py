"""资产路由：角色、参考图、媒体素材、抖音链接导入。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import media, schemas
from ..config import Settings
from ..db import Database
from ..domain import (
    Asset,
    Character,
    CharacterImage,
    CharacterImageGroup,
    ImportRecord,
    Job,
    JobStatus,
)
from ..services import paginate_query
from ..services_assets import (
    asset_or_404,
    asset_path,
    character_or_404,
    create_import,
    delete_asset,
    delete_character,
    delete_character_image,
    register_asset_file,
    retry_import,
    set_primary_image,
    update_character,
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


def _storage(request: Request) -> Path:
    settings: Settings = request.app.state.settings
    return settings.data_dir


# ---------- 角色 ----------


@router.get("/characters", tags=["characters"])
def list_characters(session: Session = SessionDep):
    rows = session.execute(select(Character).order_by(Character.created_at.desc())).scalars().all()
    return [_character_out(c) for c in rows]


@router.post("/characters", status_code=201, tags=["characters"])
def create_character(body: schemas.CharacterCreate, session: Session = SessionDep):
    character = Character(name=body.name.strip(), description=body.description, tags=body.tags)
    session.add(character)
    session.flush()
    return _character_out(character)


@router.get("/characters/{character_id}", tags=["characters"])
def get_character(character_id: str, session: Session = SessionDep):
    return _character_out(character_or_404(session, character_id))


@router.patch("/characters/{character_id}", tags=["characters"])
def patch_character(character_id: str, body: schemas.CharacterUpdate, session: Session = SessionDep):
    character = character_or_404(session, character_id)
    updated = update_character(
        session, character,
        revision=body.revision, name=body.name, description=body.description,
        tags=body.tags, status=body.status,
    )
    return _character_out(updated)


@router.delete("/characters/{character_id}", status_code=204, tags=["characters"])
def remove_character(character_id: str, session: Session = SessionDep):
    delete_character(session, character_or_404(session, character_id))


def _next_image_order(character, group_id: str | None) -> int:
    """新参考图排到所在分区（同分组或全部未分组）末尾。"""
    return max((img.sort_order for img in character.images if img.group_id == group_id), default=-1) + 1


@router.post("/characters/{character_id}/images", status_code=201, tags=["characters"])
async def upload_character_image(
    character_id: str,
    request: Request,
    file: UploadFile = File(...),
    group_id: str | None = Form(None),
    session: Session = SessionDep,
):
    character = character_or_404(session, character_id)
    asset = await _register_upload(session, request, file, "image")
    if group_id and session.get(CharacterImageGroup, group_id) is None:
        raise HTTPException(status_code=422, detail={"code": "group_not_found", "message": "分组不存在"})
    image = CharacterImage(
        character_id=character.id, asset_id=asset.id, source="upload", group_id=group_id,
        sort_order=_next_image_order(character, group_id),
    )
    session.add(image)
    session.flush()
    return {
        "id": image.id, "asset_id": asset.id, "is_primary": image.is_primary,
        "source": image.source, "group_id": image.group_id,
    }


@router.post("/characters/{character_id}/groups", status_code=201, tags=["characters"])
def create_character_group(
    character_id: str, body: schemas.CharacterGroupCreate, session: Session = SessionDep
):
    character = character_or_404(session, character_id)
    name = body.name.strip()
    if any(g.name == name for g in character.image_groups):
        raise HTTPException(status_code=409, detail={"code": "duplicate_group", "message": "同名分组已存在"})
    group = CharacterImageGroup(character_id=character.id, name=name)
    session.add(group)
    session.flush()
    return {"id": group.id, "name": group.name, "created_at": group.created_at}


@router.patch("/characters/{character_id}/groups/{group_id}", tags=["characters"])
def rename_character_group(
    character_id: str, group_id: str, body: schemas.CharacterGroupUpdate, session: Session = SessionDep
):
    character = character_or_404(session, character_id)
    group = session.get(CharacterImageGroup, group_id)
    if group is None or group.character_id != character.id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "分组不存在"})
    name = body.name.strip()
    if any(g.id != group.id and g.name == name for g in character.image_groups):
        raise HTTPException(status_code=409, detail={"code": "duplicate_group", "message": "同名分组已存在"})
    group.name = name
    session.flush()
    return {"id": group.id, "name": group.name, "created_at": group.created_at}


@router.delete("/characters/{character_id}/groups/{group_id}", status_code=204, tags=["characters"])
def remove_character_group(
    character_id: str, group_id: str, session: Session = SessionDep
):
    """删除分组：组内参考图移出为未分组，不删除图片。"""
    character = character_or_404(session, character_id)
    group = session.get(CharacterImageGroup, group_id)
    if group is None or group.character_id != character.id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "分组不存在"})
    for image in group.images:
        image.group_id = None
    session.delete(group)
    session.flush()


@router.post("/characters/{character_id}/groups/reorder", tags=["characters"])
def reorder_character_groups(
    character_id: str, body: schemas.CharacterGroupOrder, session: Session = SessionDep
):
    """分组拖拽排序：提交该角色全部分组的新顺序。"""
    character = character_or_404(session, character_id)
    groups = {g.id: g for g in character.image_groups}
    if len(body.group_ids) != len(groups) or set(body.group_ids) != set(groups):
        raise HTTPException(status_code=422, detail={"code": "invalid_order", "message": "排序列表与现有分组不一致"})
    for index, group_id in enumerate(body.group_ids):
        groups[group_id].sort_order = index
    session.flush()
    return {"ok": True}


@router.post("/characters/{character_id}/images/reorder", tags=["characters"])
def reorder_character_images(
    character_id: str, body: schemas.CharacterImageOrder, session: Session = SessionDep
):
    """组内图片拖拽排序：提交同一分区（分组或全部未分组）内的新顺序。"""
    character = character_or_404(session, character_id)
    section = {img.id: img for img in character.images if img.group_id == body.group_id}
    if len(body.image_ids) != len(section) or set(body.image_ids) != set(section):
        raise HTTPException(status_code=422, detail={"code": "invalid_order", "message": "排序列表与分区内图片不一致"})
    for index, image_id in enumerate(body.image_ids):
        section[image_id].sort_order = index
    session.flush()
    return {"ok": True}


@router.patch("/characters/{character_id}/images/{image_id}", tags=["characters"])
def update_character_image(
    character_id: str, image_id: str, body: schemas.CharacterImageUpdate, session: Session = SessionDep
):
    """调整参考图分组；group_id 传 null 表示移出分组。"""
    character = character_or_404(session, character_id)
    image = session.get(CharacterImage, image_id)
    if image is None or image.character_id != character.id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "参考图不存在"})
    if body.group_id is not None:
        group = session.get(CharacterImageGroup, body.group_id)
        if group is None or group.character_id != character.id:
            raise HTTPException(status_code=422, detail={"code": "group_not_found", "message": "分组不存在"})
    image.group_id = body.group_id
    session.flush()
    return {
        "id": image.id, "asset_id": image.asset_id, "is_primary": image.is_primary,
        "source": image.source, "group_id": image.group_id,
    }


@router.post("/characters/{character_id}/images/generate", status_code=202, tags=["characters"])
def generate_character_image(
    character_id: str,
    body: schemas.ImageGenerate,
    session: Session = SessionDep,
):
    character = character_or_404(session, character_id)
    if body.group_id and session.get(CharacterImageGroup, body.group_id) is None:
        raise HTTPException(status_code=422, detail={"code": "group_not_found", "message": "分组不存在"})
    job = Job(
        kind="image_generation",
        status=JobStatus.queued.value,
        payload={
            "character_id": character.id,
            "prompt": body.prompt,
            "provider_config_id": body.provider_config_id,
            "group_id": body.group_id,
        },
    )
    session.add(job)
    session.flush()
    return {"job_id": job.id, "status": job.status}


@router.patch("/characters/{character_id}/images/{image_id}/primary", tags=["characters"])
def primary_character_image(character_id: str, image_id: str, session: Session = SessionDep):
    character = character_or_404(session, character_id)
    set_primary_image(session, character, image_id)
    return {"ok": True}


@router.delete("/characters/{character_id}/images/{image_id}", status_code=204, tags=["characters"])
def remove_character_image(character_id: str, image_id: str, session: Session = SessionDep):
    character = character_or_404(session, character_id)
    image = session.get(CharacterImage, image_id)
    if image is None or image.character_id != character.id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "参考图不存在"})
    delete_character_image(session, image)


# ---------- 素材 ----------


@router.get("/assets", tags=["assets"])
def list_assets(
    session: Session = SessionDep,
    kind: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    stmt = select(Asset).order_by(Asset.created_at.desc())
    # 图片素材页上传/生成的参考图归角色管理，任务生成产物归任务工作台，均不在媒体库列表显示
    stmt = stmt.where(Asset.id.not_in(select(CharacterImage.asset_id)))
    stmt = stmt.where(
        Asset.source.not_in(["generated", "task_output", "render", "shot_output", "shot_audio"])
    )
    if kind:
        stmt = stmt.where(Asset.kind == kind)
    items, total = paginate_query(session, stmt, page, page_size)
    return {
        "items": [_asset_out(a) for a in items],
        "meta": {"total": total, "page": page, "page_size": page_size},
    }


@router.post("/assets", status_code=201, tags=["assets"])
async def upload_asset(request: Request, file: UploadFile = File(...), session: Session = SessionDep):
    try:
        kind = media.classify_kind(file.filename or "", file.content_type)
    except media.MediaError as exc:
        raise HTTPException(status_code=422, detail={"code": "unsupported_type", "message": str(exc)}) from exc
    if kind == "image":
        raise HTTPException(
            status_code=422,
            detail={"code": "unsupported_kind", "message": "媒体素材仅支持音频与视频文件，图片请通过角色参考图上传"},
        )
    asset = await _register_upload(session, request, file, kind)
    return _asset_out(asset)


@router.get("/assets/{asset_id}", tags=["assets"])
def get_asset(asset_id: str, session: Session = SessionDep):
    return _asset_out(asset_or_404(session, asset_id))


@router.patch("/assets/{asset_id}", tags=["assets"])
def rename_asset(asset_id: str, body: schemas.AssetUpdate, session: Session = SessionDep):
    """重命名素材显示名称（不改磁盘文件）。"""
    asset = asset_or_404(session, asset_id)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail={"code": "invalid_name", "message": "名称不能为空"})
    asset.original_name = name
    return _asset_out(asset)


@router.delete("/assets/{asset_id}", status_code=204, tags=["assets"])
def remove_asset(asset_id: str, request: Request, session: Session = SessionDep):
    delete_asset(session, _storage(request), asset_or_404(session, asset_id))


@router.get("/assets/{asset_id}/content", tags=["assets"])
def asset_content(asset_id: str, request: Request, session: Session = SessionDep):
    """支持范围请求的媒体内容（预览）。"""
    asset = asset_or_404(session, asset_id)
    path = asset_path(_storage(request), asset)
    total = path.stat().st_size
    spec = media.parse_range(request.headers.get("range"), total)
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Type": media.content_type_for(path),
    }
    if spec is None:
        data = path.read_bytes()
        headers["Content-Length"] = str(len(data))
        return Response(content=data, status_code=200, headers=headers, media_type=headers["Content-Type"])
    length = spec.end - spec.start + 1
    with path.open("rb") as fh:
        fh.seek(spec.start)
        data = fh.read(length)
    headers["Content-Length"] = str(len(data))
    headers["Content-Range"] = f"bytes {spec.start}-{spec.end}/{total}"
    return Response(content=data, status_code=206, headers=headers, media_type=headers["Content-Type"])


# ---------- 导入 ----------


@router.get("/imports", tags=["imports"])
def list_imports(session: Session = SessionDep):
    rows = session.execute(select(ImportRecord).order_by(ImportRecord.created_at.desc())).scalars().all()
    return [_import_out(r) for r in rows]


@router.post("/imports", status_code=202, tags=["imports"])
def create_import_endpoint(body: schemas.ImportCreate, session: Session = SessionDep):
    record, job = create_import(session, **body.model_dump(exclude_unset=True))
    return {"import_job_id": job.id, "import_id": record.id, "status": job.status}


@router.post("/imports/{import_id}/retry", status_code=202, tags=["imports"])
def retry_import_endpoint(import_id: str, session: Session = SessionDep):
    record = session.get(ImportRecord, import_id)
    if record is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "导入记录不存在"})
    _record, job = retry_import(session, record)
    return {"import_job_id": job.id, "status": job.status}


# ---------- 内部 ----------


async def _register_upload(session: Session, request: Request, file: UploadFile, kind: str | None) -> Asset:
    """分块读取上传 → 临时文件 → 登记受管资产（流式，避免整文件驻留内存）。"""
    settings: Settings = request.app.state.settings
    tmp_dir = settings.data_dir / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"upload-{file.filename or 'file'}"
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with tmp_path.open("wb") as fh:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
        if kind is None:
            kind = media.classify_kind(file.filename or "", file.content_type)
        return register_asset_file(session, settings.data_dir, tmp_path, file.filename or "upload", kind=kind)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _character_out(c: Character) -> dict:
    return {
        "id": c.id, "name": c.name, "description": c.description, "tags": c.tags,
        "status": c.status, "revision": c.revision,
        "created_at": c.created_at, "updated_at": c.updated_at,
        "groups": [
            {"id": g.id, "name": g.name, "created_at": g.created_at}
            for g in sorted(c.image_groups, key=lambda g: (g.sort_order, g.created_at))
        ],
        "images": [
            {
                "id": img.id, "asset_id": img.asset_id, "is_primary": img.is_primary,
                "source": img.source, "group_id": img.group_id, "created_at": img.created_at,
            }
            for img in sorted(c.images, key=lambda img: (img.sort_order, img.created_at))
        ],
    }


def _asset_out(a: Asset) -> dict:
    return {
        "id": a.id, "kind": a.kind, "original_name": a.original_name,
        "size_bytes": a.size_bytes, "checksum": a.checksum, "media_info": a.media_info,
        "source": a.source, "source_url": a.source_url, "created_at": a.created_at,
    }


def _import_out(r: ImportRecord) -> dict:
    return {
        "id": r.id, "kind": r.kind, "url": r.url, "status": r.status,
        "results": r.results, "options": r.options, "created_at": r.created_at,
    }
