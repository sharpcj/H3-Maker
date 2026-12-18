"""任务处理器（M1/M2）：图片生成、抖音导入、歌曲分析、歌词识别/对齐、分镜草案。

共享工具置于本模块；M3/M4 处理器见 render_handlers.py。
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from sqlalchemy import select

from . import media
from .domain import (
    AnalysisRevision,
    Asset,
    Character,
    CharacterImage,
    CharacterImageGroup,
    ImportRecord,
    LyricsRevision,
    PromptRevision,
    ProviderConfig,
    Shot,
    StoryboardRevision,
    Task,
    utcnow,
)
from .jobs_registry import JobContext, register_handler
from .providers import Capability, ProviderError, build_provider, get_provider


# ---------- 通用工具 ----------


def asset_path(storage_root: Path, asset: Asset) -> Path:
    return storage_root / asset.managed_path


def _sha16(*parts: object) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:40]


def shot_fingerprint(shot: Shot, prompt: PromptRevision | None, config_id: str | None) -> str:
    return _sha16(
        shot.id, shot.revision, shot.seq, shot.start_ms, shot.end_ms, shot.scene, shot.action,
        prompt.id if prompt else None, config_id,
    )


# ---------- M1：图片生成 ----------


@register_handler("image_generation", idempotent_local=True)
def image_generation_handler(ctx: JobContext) -> dict:
    with ctx.session_factory() as session:
        from .services_assets import register_asset_file

        payload = dict(ctx.payload)
        character_id = payload.get("character_id")
        prompt_text = payload.get("prompt", "")
        config_row = get_provider(session, Capability.image, payload.get("provider_config_id"))
        provider = build_provider(config_row)

        workdir = ctx.storage_root / "jobs" / ctx.job_id
        workdir.mkdir(parents=True, exist_ok=True)
        result = provider.generate({"prompt": prompt_text, "width": payload.get("width", 512), "height": payload.get("height", 512)}, workdir)

        src = Path(result["path"])
        asset = register_asset_file(
            session, ctx.storage_root, src, f"generated-{ctx.job_id}.png",
            kind="image", source="generated",
        )
        image = None
        if character_id:
            character = session.get(Character, character_id)
            if character is not None:
                group_id = payload.get("group_id")
                if group_id and session.get(CharacterImageGroup, group_id) is None:
                    group_id = None
                image = CharacterImage(
                    character_id=character_id, asset_id=asset.id,
                    source="generated", generation_job_id=ctx.job_id,
                    group_id=group_id,
                    sort_order=max((img.sort_order for img in character.images
                                    if img.group_id == group_id), default=-1) + 1,
                )
                session.add(image)
        session.flush()
        return {
            "asset_id": asset.id,
            "character_image_id": image.id if image else None,
            "width": result.get("width"),
            "height": result.get("height"),
        }


# ---------- 多平台链接导入（保留旧作业类型以兼容历史任务） ----------


@register_handler("media_import", idempotent_local=True)
@register_handler("douyin_import", idempotent_local=True)
def douyin_import_handler(ctx: JobContext) -> dict:
    from .services_assets import register_asset_file

    payload = dict(ctx.payload)

    # 阶段 A：读取导入记录与服务配置
    with ctx.session_factory() as session:
        record = session.get(ImportRecord, payload.get("import_id"))
        if record is None:
            raise ProviderError("导入记录不存在")
        url = record.url
        record_id = record.id
        previous = (
            {item.get("type"): item for item in (record.results or []) if item.get("asset_id")}
            if payload.get("retry")
            else {}
        )
        config_row = get_provider(session, Capability.media_import, payload.get("provider_config_id"))
        config_id = config_row.id

        existing_video = None
        if "video" in previous and "audio" not in previous:
            video_asset = session.get(Asset, previous["video"]["asset_id"])
            if video_asset and asset_path(ctx.storage_root, video_asset).is_file():
                existing_video = str(asset_path(ctx.storage_root, video_asset))
        options = dict(record.options or {})
        options.setdefault("name", "历史导入素材")
        platform = record.kind
        record.status = "running"
        session.commit()

    # 下载和转码均在事务外；独立进程支持取消及超时。
    with ctx.session_factory() as session:
        provider = build_provider(session.get(ProviderConfig, config_id))
    workdir = ctx.storage_root / "jobs" / ctx.job_id
    from .jobs_registry import JobCancelled
    try:
        if provider.adapter_type == "download_factory":
            result = provider.parse(url, workdir, options=options, platform=platform,
                                    cancel_check=ctx.cancel_check, existing_video=existing_video)
        else:
            result = provider.parse(url, workdir)
    except JobCancelled:
        with ctx.session_factory() as session:
            record = session.get(ImportRecord, record_id)
            record.status = "cancelled"
            session.commit()
        raise
    except Exception as exc:
        # 不将可能带认证信息的第三方错误原文发回界面。
        result = {"errors": [{"type": kind, "error": str(exc) if isinstance(exc, ProviderError) else "素材导入失败，请检查依赖、网络、链接和时间区间"}
                             for kind in ("video", "audio")]}

    if ctx.cancel_check():
        with ctx.session_factory() as session:
            session.get(ImportRecord, record_id).status = "cancelled"
            session.commit()
        raise JobCancelled("已取消素材导入")

    with ctx.session_factory() as session:
        record = session.get(ImportRecord, record_id)
        new_results = []
        parts = [(kind, result.get(kind)) for kind in ("video", "audio")]
        if result.get("images"):
            parts = [(f"image:{i}", part) for i, part in enumerate(result["images"])]
            parts += [(e["type"], None) for e in result.get("errors", []) if e.get("type", "").startswith("image:")]
        for item_type, part in parts:
            if item_type in previous:
                new_results.append(previous[item_type])
                continue
            kind = "image" if item_type.startswith("image:") else item_type
            if part:
                try:
                    path = Path(part["path"])
                    if not path.resolve().is_relative_to(workdir.resolve()) or path.is_symlink():
                        raise ProviderError("下载结果路径异常")
                    name = options["name"]
                    if kind == "image" and len(result.get("images", [])) > 1:
                        name += f"_{int(item_type.split(':')[1]) + 1:02d}"
                    filename = name + path.suffix.lower()
                    asset = register_asset_file(session, ctx.storage_root, path, filename,
                                                kind=kind, source=f"{platform}_import", source_url=url,
                                                preserve_filename=True)
                    new_results.append({"type": item_type, "asset_id": asset.id})
                    continue
                except Exception:
                    error = "下载产物入库失败，请检查媒体文件与可用磁盘空间"
            else:
                error = next((e.get("error") for e in result.get("errors", [])
                              if e.get("type") == item_type), "未返回结果")
            new_results.append({"type": item_type, "error": error})
        # 图集重试时也保留此前成功的图片。
        known = {item["type"] for item in new_results}
        new_results.extend(item for key, item in previous.items() if key not in known)
        record.results = new_results
        has_error = any(item.get("error") for item in new_results)
        has_ok = any(item.get("asset_id") for item in new_results)
        record.status = "succeeded" if has_ok and not has_error else ("partial" if has_ok else "failed")
        session.flush()
        status = record.status
    if status == "failed":
        raise ProviderError("素材导入失败，请查看导入记录中的原因")
    return {"status": status, "results": new_results}


# ---------- M2：歌曲分析 ----------


@register_handler("song_analysis", idempotent_local=True)
def song_analysis_handler(ctx: JobContext) -> dict:
    payload = dict(ctx.payload)
    with ctx.session_factory() as session:
        task = session.get(Task, ctx.task_id) if ctx.task_id else None
        if task is None:
            raise ProviderError("任务不存在")
        if not task.reference_audio_asset_id:
            raise ProviderError("缺少参考音频，无法分析歌曲")
        audio_asset = session.get(Asset, task.reference_audio_asset_id)
        if audio_asset is None:
            raise ProviderError("参考音频素材不存在")

        source_id, source_checksum = audio_asset.id, audio_asset.checksum
        path = asset_path(ctx.storage_root, audio_asset)
        # 这条流水线只做本地技术分析；语义模型不得替代实际解码和能量计算。
        config_row = session.scalar(select(ProviderConfig).where(
            ProviderConfig.capability == Capability.audio_analysis.value,
            ProviderConfig.adapter_type == 'local_audio').order_by(ProviderConfig.created_at.desc()).limit(1))
        if not config_row:
            raise ProviderError('本地音频服务尚未初始化，请重启 API')
        provider = build_provider(config_row)
        snapshot = {"id": config_row.id, "adapter_type": config_row.adapter_type, "config": config_row.config}
    result = provider.analyze(path, {"workdir": str(ctx.storage_root / 'jobs' / ctx.job_id),
                                    "window_seconds": payload.get("window_seconds", .25),
                                    "cancel_check": ctx.cancel_check})
    result.update({"source_asset_id": source_id, "source_checksum": source_checksum})
    with ctx.session_factory() as session:
        if session.get(Task, ctx.task_id).reference_audio_asset_id != source_id:
            raise ProviderError("分析期间原曲改变，请重新分析")
        if result.get('decode_check', {}).get('passed'):
            source = session.get(Asset, source_id)
            source.media_info = {**(source.media_info or {}), 'decoded_duration_ms': result['duration_ms']}
        revision = AnalysisRevision(task_id=ctx.task_id, job_id=ctx.job_id,
                                    provider_config_snapshot=snapshot, result=result)
        session.add(revision)
        session.flush()
        return {"analysis_revision_id": revision.id, "duration_ms": result.get("duration_ms")}


# ---------- M2：歌词识别 / 对齐 ----------


@register_handler("lyrics_transcribe", idempotent_local=True)
def lyrics_transcribe_handler(ctx: JobContext) -> dict:
    """识别或对齐歌词：payload 带 text 时走人工文本对齐（manual），否则走识别（recognized）。"""
    payload = dict(ctx.payload)
    with ctx.session_factory() as session:
        task = session.get(Task, ctx.task_id) if ctx.task_id else None
        if task is None:
            raise ProviderError("任务不存在")
        if not task.reference_audio_asset_id:
            raise ProviderError("缺少参考音频")
        audio_asset = session.get(Asset, task.reference_audio_asset_id)
        path = asset_path(ctx.storage_root, audio_asset)

        manual_text = (payload.get("text") or "").strip()
        if manual_text:
            capability = Capability.alignment
            config_row = get_provider(session, capability, payload.get("provider_config_id"))
            result = build_provider(config_row).align(path, manual_text, {"word_level": payload.get("word_level", False)})
            kind, source = "manual", "manual_import"
        else:
            capability = Capability.transcription
            config_row = get_provider(session, capability, payload.get("provider_config_id"))
            result = build_provider(config_row).transcribe(path, {})
            kind, source = "recognized", config_row.adapter_type

        revision = LyricsRevision(
            task_id=task.id,
            kind=kind,
            text="\n".join(line.get("text", "") for line in result.get("lines", [])),
            lines=result.get("lines", []),
            alignment_precision=result.get("precision", "none"),
            source=source,
        )
        session.add(revision)
        session.flush()
        return {"lyrics_revision_id": revision.id, "precision": revision.alignment_precision}


# ---------- M2：分镜草案与提示词 ----------


@register_handler("storyboard_generation", idempotent_local=True)
def storyboard_generation_handler(ctx: JobContext) -> dict:
    payload = dict(ctx.payload)
    with ctx.session_factory() as session:
        task = session.get(Task, ctx.task_id) if ctx.task_id else None
        if task is None:
            raise ProviderError("任务不存在")

        description = task.prompt
        character_name = None
        if task.reference_image_ids:
            image = session.get(CharacterImage, task.reference_image_ids[0])
            if image is not None:
                character = session.get(Character, image.character_id)
                character_name = character.name if character else None

        # 时长来源：最新歌曲分析；缺失时探测参考音频
        duration_ms = 0
        analysis = session.scalar(
            select(AnalysisRevision).where(AnalysisRevision.task_id == task.id)
            .order_by(AnalysisRevision.created_at.desc()).limit(1)
        )
        if analysis and (analysis.result or {}).get("source_asset_id") != task.reference_audio_asset_id:
            analysis = None
        if analysis:
            duration_ms = int((analysis.result or {}).get("duration_ms") or 0)
        if duration_ms <= 0 and task.reference_audio_asset_id:
            audio_asset = session.get(Asset, task.reference_audio_asset_id)
            if audio_asset and audio_asset.media_info:
                duration_ms = int(audio_asset.media_info.get("duration_ms") or 0)
        if duration_ms <= 0:
            raise ProviderError("无法确定歌曲时长：请先完成歌曲分析或检查参考音频")

        llm_config = get_provider(session, Capability.llm, payload.get("provider_config_id"))
        llm = build_provider(llm_config)
        draft = llm.complete(
            {
                "task": "storyboard_draft",
                "duration_ms": duration_ms,
                "description": description,
                "characters": [character_name] if character_name else [],
                "timeline_fps": 24,
                "max_shot_duration_ms": task.duration_seconds * 1000,
                "quiet_candidates": (analysis.result or {}).get("volume", {}).get("quiet_candidates", []) if analysis else [],
            }
        )

        storyboard = StoryboardRevision(
            task_id=task.id,
            status="draft",
            based_on={"duration_ms": duration_ms, "llm_config_id": llm_config.id},
            note=draft.get("note", ""),
        )
        session.add(storyboard)
        session.flush()

        video_config = get_provider(session, Capability.video, payload.get("video_provider_config_id"))
        video_provider = build_provider(video_config)
        from .audio_workflow import plan_draft
        candidates = (analysis.result or {}).get("volume", {}).get("quiet_candidates", []) if analysis else []
        max_seconds = min(task.duration_seconds, int(video_provider.capabilities().get("duration_range_ms", [1000, 15000])[1]) // 1000)
        planned = plan_draft(draft.get("shots", []), duration_ms, max_seconds, candidates)
        storyboard.based_on = {**storyboard.based_on, "timeline_fps": 24, "source_audio_asset_id": task.reference_audio_asset_id}
        prompts_created = 0
        for shot_data in planned:
            shot = Shot(
                storyboard_revision_id=storyboard.id,
                seq=int(shot_data.get("seq", 1)),
                start_frame=shot_data['start_frame'], end_frame=shot_data['end_frame'],
                start_ms=int(shot_data.get("start_ms", 0)),
                end_ms=int(shot_data.get("end_ms", 0)),
                target_duration_ms=int(shot_data.get("target_duration_ms", 0)),
                scene=shot_data.get("scene", ""),
                character=shot_data.get("character"),
                action=shot_data.get("action", ""),
                camera=shot_data.get("camera", ""),
                emotion=shot_data.get("emotion", ""),
                asset_refs=shot_data.get("asset_refs", []),
                transition=shot_data.get("transition", "cut"),
            )
            session.add(shot)
            session.flush()
            internal = _shot_internal(shot, task)
            session.add(
                PromptRevision(
                    shot_id=shot.id,
                    internal=internal,
                    final_request=video_provider.build_request(internal),
                    adapter_type=video_config.adapter_type,
                    source="generated",
                )
            )
            prompts_created += 1

        session.flush()
        return {
            "storyboard_revision_id": storyboard.id,
            "shot_count": len(planned),
            "prompts_created": prompts_created,
        }


def _shot_internal(shot: Shot, task: Task | None) -> dict:
    """镜头内部结构化提示词；task 携带 MiniMax H3 生成参数，供适配器转换。"""
    return {
        "shot_id": shot.id,
        "seq": shot.seq,
        "start_ms": shot.start_ms,
        "end_ms": shot.end_ms,
        "target_duration_ms": shot.target_duration_ms,
        "start_frame": shot.start_frame, "end_frame": shot.end_frame, "timeline_fps": 24,
        "generation_duration_seconds": shot.generation_duration_seconds,
        "scene": shot.scene,
        "character": shot.character,
        "action": shot.action,
        "camera": shot.camera,
        "emotion": shot.emotion,
        "transition": shot.transition,
        "reference_image": task.reference_image_ids[0] if task and task.reference_image_ids else None,
        "h3": (
            {
                "model": task.model,
                "resolution": task.resolution,
                "ratio": task.aspect_ratio,
                "duration": task.duration_seconds,
                "iteration_steps": task.iteration_steps,
                "watermark": task.watermark,
                "reference_image_ids": task.reference_image_ids,
                "reference_video_asset_ids": task.reference_video_asset_ids,
            }
            if task
            else {}
        ),
    }


@register_handler("audio_prepare", idempotent_local=True)
def audio_prepare_handler(ctx: JobContext) -> dict:
    from .audio_workflow import prepare_shot_audio
    from .audio_processing import write_json
    with ctx.session_factory() as session:
        storyboard = session.scalar(select(StoryboardRevision).where(
            StoryboardRevision.task_id == ctx.task_id).order_by(StoryboardRevision.created_at.desc()).limit(1))
        if not storyboard or storyboard.status != 'confirmed':
            raise ProviderError('请先确认分镜，再准备驱动音频')
        shot_ids = [shot.id for shot in storyboard.shots]
        config = get_provider(session, Capability.video)
        capabilities = build_provider(config).capabilities()
    clips = []
    for shot_id in shot_ids:
        if ctx.cancel_check():
            from .jobs_registry import JobCancelled
            raise JobCancelled('驱动音频准备已取消')
        info = prepare_shot_audio(ctx, shot_id, capabilities)
        clips.append({key: value for key, value in info.items() if key != 'path'})
    manifest = ctx.storage_root / 'jobs' / ctx.job_id / 'audio' / '分镜记录.json'
    write_json(manifest, {'task_id': ctx.task_id, 'timeline_fps': 24, 'clips': clips})
    return {'clips': clips, 'manifest_path': str(manifest.relative_to(ctx.storage_root))}
