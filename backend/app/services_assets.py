"""资产、角色与导入服务（M1）。

文件约定：受管目录 assets/<asset-id>/，文件名用内部 ID，原始名称仅作元数据；
导入默认复制管理（技术方案第 10 节）。删除前检查引用，优先归档。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import media
from .domain import (
    Asset,
    Character,
    CharacterImage,
    ImportRecord,
    Job,
    JobStatus,
    Project,
    Task,
)


def _checksum_stream(chunks: list[bytes]) -> str:
    digest = hashlib.sha256()
    for chunk in chunks:
        digest.update(chunk)
    return digest.hexdigest()


def register_asset_file(
    session: Session,
    storage_root: Path,
    src_path: Path,
    original_name: str,
    kind: str | None = None,
    source: str = "upload",
    source_url: str | None = None,
) -> Asset:
    """把已落盘的临时文件登记为受管资产：校验和 → 探测 → 移入受管目录。"""
    if kind is None:
        kind = media.classify_kind(original_name)
    if kind not in ("audio", "video", "image"):
        raise HTTPException(status_code=422, detail={"code": "invalid_asset_kind", "message": f"无效素材类型: {kind}"})

    from .domain import new_id as _new_id

    asset_id = _new_id()
    asset = Asset(
        id=asset_id,
        kind=kind,
        original_name=Path(original_name).name[:500],
        source=source,
        source_url=source_url,
    )

    dest_dir = storage_root / "assets" / asset_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(original_name).suffix.lower() or (".wav" if kind == "audio" else ".mp4" if kind == "video" else ".png")
    dest = dest_dir / f"original{suffix}"

    digest = hashlib.sha256()
    with src_path.open("rb") as fin, dest.open("wb") as fout:
        while True:
            chunk = fin.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            fout.write(chunk)
    asset.checksum = digest.hexdigest()
    asset.size_bytes = dest.stat().st_size
    asset.managed_path = str(dest.relative_to(storage_root))

    if kind in ("audio", "video"):
        try:
            asset.media_info = media.probe_media(dest)
        except media.MediaError:
            # 探测失败仍登记但标记错误信息，由检查/预览环节暴露
            asset.media_info = {"probe_error": "文件无法解码"}
    session.add(asset)
    session.flush()
    return asset


def asset_or_404(session: Session, asset_id: str) -> Asset:
    asset = session.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "素材不存在"})
    return asset


def asset_path(storage_root: Path, asset: Asset) -> Path:
    path = storage_root / asset.managed_path
    if not path.is_file():
        raise HTTPException(status_code=410, detail={"code": "asset_missing", "message": "受管文件缺失"})
    return path


def delete_asset(session: Session, storage_root: Path, asset: Asset) -> None:
    """删除素材前检查引用（PRD 6.2）：项目封面 / 任务参考音频、参考视频。"""
    refs = []
    if session.scalar(
        select(func.count()).select_from(Project).where(Project.cover_asset_id == asset.id)
    ):
        refs.append("项目封面")
    if session.scalar(
        select(func.count()).select_from(Task).where(Task.reference_audio_asset_id == asset.id)
    ):
        refs.append("任务参考音频")
    if not refs:
        # JSON 列表，简单包含匹配
        rows = session.execute(select(Task.reference_video_asset_ids)).scalars().all()
        if any(asset.id in (row or []) for row in rows):
            refs.append("任务参考视频")
    if refs:
        raise HTTPException(
            status_code=409,
            detail={"code": "asset_in_use", "message": f"素材被引用（{'、'.join(refs)}），不能删除"},
        )
    path = storage_root / asset.managed_path
    if path.is_file():
        path.unlink()
    session.delete(asset)


# ---------- 角色 ----------


def character_or_404(session: Session, character_id: str) -> Character:
    character = session.get(Character, character_id)
    if character is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "角色不存在"})
    return character


def update_character(
    session: Session,
    character: Character,
    *,
    revision: int,
    name: str | None = None,
    description: str | None = None,
    tags: list | None = None,
    status: str | None = None,
) -> Character:
    if status is not None and status not in ("active", "archived"):
        raise HTTPException(status_code=422, detail={"code": "invalid_status", "message": "无效状态"})
    from sqlalchemy import update as sa_update

    result = session.execute(
        sa_update(Character)
        .where(Character.id == character.id, Character.revision == revision)
        .values(
            name=name.strip() if name is not None else Character.name,
            description=description if description is not None else Character.description,
            tags=tags if tags is not None else Character.tags,
            status=status if status is not None else Character.status,
            revision=Character.revision + 1,
        )
    )
    if result.rowcount != 1:
        raise HTTPException(
            status_code=409,
            detail={"code": "revision_conflict", "message": f"版本冲突：当前 revision={character.revision}"},
        )
    session.expire_all()
    return session.get(Character, character.id)


def delete_character(session: Session, character: Character) -> None:
    """删除角色前检查任务参考图引用；提示归档替代。"""
    image_ids = {image.id for image in character.images}
    rows = session.execute(select(Task.reference_image_ids)).scalars().all()
    if any(image_ids & set(row or []) for row in rows):
        raise HTTPException(
            status_code=409,
            detail={"code": "character_in_use", "message": "角色的参考图被任务引用，建议归档而非删除"},
        )
    session.delete(character)


def set_primary_image(session: Session, character: Character, image_id: str) -> CharacterImage:
    image = session.get(CharacterImage, image_id)
    if image is None or image.character_id != character.id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "参考图不存在"})
    for other in character.images:
        other.is_primary = other.id == image_id
    session.flush()
    return image


def delete_character_image(session: Session, image: CharacterImage) -> None:
    rows = session.execute(select(Task.reference_image_ids)).scalars().all()
    if any(image.id in (row or []) for row in rows):
        raise HTTPException(
            status_code=409,
            detail={"code": "image_in_use", "message": "参考图被任务引用，不能删除"},
        )
    session.delete(image)


# ---------- 导入 ----------


def create_import(session: Session, url: str, kind: str = "douyin") -> tuple[ImportRecord, Job]:
    record = ImportRecord(kind=kind, url=url.strip(), status=JobStatus.queued.value)
    session.add(record)
    session.flush()
    job = Job(
        kind="douyin_import",
        status=JobStatus.queued.value,
        payload={"import_id": record.id, "url": record.url, "retry": False},
    )
    session.add(job)
    session.flush()
    return record, job


def retry_import(session: Session, record: ImportRecord) -> tuple[ImportRecord, Job]:
    failed = [item for item in (record.results or []) if item.get("error")]
    if not failed:
        raise HTTPException(
            status_code=409,
            detail={"code": "nothing_to_retry", "message": "没有失败项可重试"},
        )
    record.status = JobStatus.queued.value
    job = Job(
        kind="douyin_import",
        status=JobStatus.queued.value,
        payload={"import_id": record.id, "url": record.url, "retry": True},
    )
    session.add(job)
    session.flush()
    return record, job
