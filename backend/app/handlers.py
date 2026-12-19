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


def _llm_split_lyric_lines(storage_root: Path, text: str) -> list[str] | None:
    """若设置页已配置大模型，请其仅按自然乐句断行（不增删改字）。"""
    import urllib.request as _urllib_request

    cfg_path = storage_root / "llm_config.json"
    if not cfg_path.is_file():
        return None
    try:
        store = json.loads(cfg_path.read_text(encoding="utf-8"))
        if isinstance(store, dict) and isinstance(store.get("items"), list):
            active_id = store.get("active_id")
            items = store["items"]
            chosen = next((i for i in items if i.get("id") == active_id), None) or (items[0] if items else None)
        elif isinstance(store, dict) and store.get("base_url"):
            chosen = store
        else:
            chosen = None
        if not chosen or not str(chosen.get("base_url", "")).strip():
            return None
        base_url = str(chosen["base_url"]).strip().rstrip("/")
        api_key = str(chosen.get("api_key", "")).strip()
        model = str(chosen.get("model", "")).strip() or "default"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是歌词排版助手。请把用户提供的连续歌词按自然乐句断行，每行一句（通常 6~14 字），"
                        "严格保留原文的每一个字，不要增删改字，不要加序号或解释，只输出断行后的歌词。"
                    ),
                },
                {"role": "user", "content": text},
            ],
        }
        req = _urllib_request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with _urllib_request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = str((data.get("choices") or [{}])[0].get("message", {}).get("content", "")).strip()
            lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
            return lines if len(lines) >= 2 else None
    except Exception:
        return None


def _map_chunks_to_timestamps(
    chunks: list[str], start_ms: int, end_ms: int, words: list[dict] | None = None
) -> list[dict]:
    import re

    if len(chunks) == 1:
        return [{"start_ms": start_ms, "end_ms": end_ms, "text": chunks[0]}]

    # 优先使用 WhisperX 词级真实时间戳按字符序精确对齐每一句
    if words:
        char_times: list[tuple[int, int]] = []
        for w in words:
            token = re.sub(r"[\s，。！？、；,;!?]+", "", str(w.get("word") or ""))
            if not token:
                continue
            if "start" in w and "end" in w:
                ws = int(round(float(w["start"]) * 1000))
                we = max(ws, int(round(float(w["end"]) * 1000)))
            elif char_times:
                ws, we = char_times[-1][1], char_times[-1][1]
            else:
                ws, we = start_ms, start_ms
            n = len(token)
            for k in range(n):
                cs = ws + int((we - ws) * k / n)
                ce = ws + int((we - ws) * (k + 1) / n)
                char_times.append((cs, max(cs, ce)))

        if char_times:
            out: list[dict] = []
            idx = 0
            total_t = len(char_times)
            for i, chunk in enumerate(chunks):
                clean_len = max(1, len(re.sub(r"[\s，。！？、；,;!?]+", "", chunk)))
                c_start_idx = min(idx, total_t - 1)
                c_end_idx = (total_t - 1) if i == len(chunks) - 1 else min(total_t - 1, idx + clean_len - 1)
                s_ms = char_times[c_start_idx][0]
                last_char_s, last_char_e = char_times[c_end_idx]
                # WhisperX 对齐常把句末单字拉长覆盖到停顿空白，超过 700ms 时自然收尾，留出句间空白
                if i < len(chunks) - 1 and (last_char_e - last_char_s) > 700:
                    e_ms = last_char_s + 600
                else:
                    e_ms = max(s_ms + 200, last_char_e)
                out.append({"start_ms": s_ms, "end_ms": max(s_ms + 200, e_ms), "text": chunk})
                idx = c_end_idx + 1
            return out

    # 回退：无词级时间戳时按字数比例插值
    total_chars = sum(len(c) for c in chunks) or 1
    span = end_ms - start_ms
    cursor = start_ms
    out = []
    for i, chunk in enumerate(chunks):
        if i == len(chunks) - 1:
            seg_end = end_ms
        else:
            dur = max(300, int(round(span * (len(chunk) / total_chars))))
            seg_end = min(end_ms, cursor + dur)
        out.append({"start_ms": cursor, "end_ms": max(cursor, seg_end), "text": chunk})
        cursor = seg_end
    return out


def _split_whisperx_segment(seg: dict, storage_root: Path | None = None) -> list[dict]:
    """按自然语义断句：优先用已配置大模型按乐句断行，再用 WhisperX 词级时间戳精确对齐每句起止时间。"""
    import re

    text = str(seg.get("text") or "").strip()
    if not text:
        return []
    start_ms = int(round(float(seg.get("start", 0.0)) * 1000))
    end_ms = max(start_ms + 200, int(round(float(seg.get("end", 0.0)) * 1000)))
    words = seg.get("words") or []

    # 1. 较长片段优先请已配置的大模型做自然乐句断行（保证语义100%完整）
    if storage_root is not None and len(text) > 14:
        llm_lines = _llm_split_lyric_lines(storage_root, text)
        if llm_lines:
            return _map_chunks_to_timestamps(llm_lines, start_ms, end_ms, words=words)

    # 2. 其次按标点/空白断句
    chunks = [p.strip() for p in re.split(r"[，。！？、；,;!?]+|\s+", text) if p.strip()]
    if not chunks:
        chunks = [text]
    return _map_chunks_to_timestamps(chunks, start_ms, end_ms, words=words)


def _transcribe_with_local_whisperx(
    audio_file: Path, workdir: Path, storage_root: Path | None = None
) -> dict | None:
    """若本机存在 ~/whisperx.sh（且非 pytest 环境），调用 WhisperX 真实识别歌词与时间戳。"""
    import os
    import subprocess

    if os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    script = Path(os.environ.get("H3MAKER_WHISPERX_SH", str(Path.home() / "whisperx.sh")))
    if not script.is_file():
        return None

    workdir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "bash",
        str(script),
        str(audio_file),
        "--language", "zh",
        "--output_format", "json",
        "--output_dir", str(workdir),
        "--device", "cpu",
        "--compute_type", "int8",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise ProviderError(f"WhisperX 识别失败 (code={proc.returncode}): {err}")

    json_file = workdir / f"{audio_file.stem}.json"
    if not json_file.is_file():
        candidates = sorted(workdir.glob("*.json"))
        if not candidates:
            raise ProviderError("WhisperX 未产出 JSON 字幕文件")
        json_file = candidates[0]

    data = json.loads(json_file.read_text(encoding="utf-8"))
    lines: list[dict] = []
    for seg in data.get("segments") or []:
        lines.extend(_split_whisperx_segment(seg, storage_root=storage_root))
    return {"lines": lines, "precision": "sentence"}


@register_handler("lyrics_transcribe", idempotent_local=True)
def lyrics_transcribe_handler(ctx: JobContext) -> dict:
    """识别或对齐歌词：payload 带 text 时走人工文本对齐（manual），否则优先调用本机 WhisperX 识别。"""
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
            whisperx_dir = ctx.storage_root / "jobs" / ctx.job_id / "whisperx"
            wx_result = _transcribe_with_local_whisperx(path, whisperx_dir, ctx.storage_root)
            if wx_result is not None:
                result = wx_result
                kind, source = "recognized", "whisperx"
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

        # 最终提示词优先 prompt，为空时用创作要求 brief
        description = task.prompt or task.brief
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
        if duration_ms <= 0 and task.duration_seconds:
            duration_ms = int(task.duration_seconds) * 1000
        if duration_ms <= 0:
            raise ProviderError("无法确定视频总时长：请检查任务时长或参考音频")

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
        min_seconds = 12 if duration_ms > 25_000 else 0
        max_seconds = 20
        planned = plan_draft(
            draft.get("shots", []),
            duration_ms,
            max_seconds,
            candidates,
            min_seconds=min_seconds,
        )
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


def _format_srt_ts(ms: int) -> str:
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _hex_to_ass_color(hex_color: str, default: str = "&H00FFFFFF") -> str:
    s = (hex_color or "").strip().lstrip("#")
    if len(s) != 6:
        return default
    try:
        r, g, b = s[0:2], s[2:4], s[4:6]
        int(s, 16)
        return f"&H00{b.upper()}{g.upper()}{r.upper()}"
    except ValueError:
        return default


def _load_task_subtitle_style(storage_root: Path, task_id: str) -> dict:
    path = storage_root / "task_subtitle_styles.json"
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get(task_id), dict):
                return data[task_id]
        except Exception:
            pass
    return {"enabled": True}


def _build_ass_force_style(style_cfg: dict) -> str:
    font_name = str(style_cfg.get("font_name") or "").strip()
    font_size = int(style_cfg.get("font_size") or 22)
    primary = _hex_to_ass_color(str(style_cfg.get("primary_color") or "#FFFFFF"), "&H00FFFFFF")
    outline_enabled = bool(style_cfg.get("outline_enabled", True))
    outline_color = _hex_to_ass_color(str(style_cfg.get("outline_color") or "#000000"), "&H00000000")
    bold = 1 if style_cfg.get("bold") else 0
    italic = 1 if style_cfg.get("italic") else 0

    # 根据左右/上下滑块百分比 (0~100) 映射到 ASS 对齐方式与边距
    pos_x = float(style_cfg.get("pos_x", 50))
    pos_y = float(style_cfg.get("pos_y", 88))
    if pos_x < 33:
        h_align = 1  # 左
    elif pos_x > 67:
        h_align = 3  # 右
    else:
        h_align = 2  # 中

    if pos_y < 33:
        v_offset = 6  # 顶部 (7,8,9)
        margin_v = max(8, int(pos_y * 2.4))
    elif pos_y > 67:
        v_offset = 0  # 底部 (1,2,3)
        margin_v = max(8, int((100 - pos_y) * 2.4))
    else:
        v_offset = 3  # 居中 (4,5,6)
        margin_v = 0

    alignment = v_offset + h_align
    parts = [
        f"FontSize={font_size}",
        f"PrimaryColour={primary}",
        f"OutlineColour={outline_color}",
        "BorderStyle=1",
        f"Outline={2 if outline_enabled else 0}",
        f"Shadow={1 if outline_enabled else 0}",
        f"Bold={bold}",
        f"Italic={italic}",
        f"Alignment={alignment}",
        f"MarginV={margin_v}",
    ]
    if font_name:
        parts.insert(0, f"FontName={font_name}")
    return ",".join(parts)


def _burn_lyrics_subtitles(
    raw_mp4: Path, lines: list[dict], workdir: Path, style_cfg: dict | None = None
) -> Path:
    """将 LyricsRevision.lines 导出为 SRT 并用 ffmpeg 烧录为硬字幕；未开启或失败时回退原视频。"""
    import subprocess

    cfg = style_cfg or {"enabled": True}
    if cfg.get("enabled") is False:
        return raw_mp4

    valid = [ln for ln in (lines or []) if str(ln.get("text") or "").strip()]
    if not valid:
        return raw_mp4

    srt_lines: list[str] = []
    for idx, ln in enumerate(valid, start=1):
        start_ms = int(ln.get("start_ms", 0))
        end_ms = max(start_ms + 200, int(ln.get("end_ms", start_ms + 2000)))
        text = str(ln.get("text", "")).strip()
        srt_lines.append(f"{idx}\n{_format_srt_ts(start_ms)} --> {_format_srt_ts(end_ms)}\n{text}\n")

    srt_file = workdir / "subtitles.srt"
    srt_file.write_text("\n".join(srt_lines), encoding="utf-8")

    subtitled_mp4 = workdir / f"{raw_mp4.stem}-sub.mp4"
    style = _build_ass_force_style(cfg)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", raw_mp4.name,
        "-vf", f"subtitles={srt_file.name}:force_style='{style}'",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        subtitled_mp4.name,
    ]
    proc = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=300)
    if proc.returncode == 0 and subtitled_mp4.is_file() and subtitled_mp4.stat().st_size > 0:
        return subtitled_mp4
    return raw_mp4


@register_handler("direct_video_generation", idempotent_local=True)
def direct_video_generation_handler(ctx: JobContext) -> dict:
    """短视频直出（≤25s）处理器：按任务工作模式自动切换 Tela 引擎并生成完整视频。"""
    from .domain import TaskStatus
    from .providers.tela import TelaClient, TelaClientError, load_engine_base_url
    from .services_assets import register_asset_file

    with ctx.session_factory() as session:
        task_id = ctx.payload.get("task_id") or ctx.task_id
        task = session.get(Task, task_id)
        if task is None:
            raise ProviderError("任务不存在")
        mode = task.model or "ref2va_fast"
        prompt_text = (task.prompt or "").strip() or (task.brief or "").strip()
        resolution = task.resolution or "1280x704"
        duration_seconds = int(task.duration_seconds or 6)
        task_name = task.name

    base_url = load_engine_base_url(ctx.storage_root)
    client = TelaClient(base_url)

    tela_payload: dict = {
        "model": mode,
        "prompt": prompt_text,
        "size": resolution,
        "seconds": str(duration_seconds),
    }

    workdir = ctx.storage_root / "jobs" / ctx.job_id
    workdir.mkdir(parents=True, exist_ok=True)
    out_file = workdir / f"video-{ctx.job_id}.mp4"

    try:
        result = client.generate_and_download(
            mode=mode,
            payload=tela_payload,
            dest_path=out_file,
        )
    except TelaClientError as exc:
        raise ProviderError(str(exc)) from exc

    with ctx.session_factory() as session:
        # 若已有歌词/字幕版本，自动用 ffmpeg 烧录同步硬字幕
        latest_lyrics = session.scalar(
            select(LyricsRevision)
            .where(LyricsRevision.task_id == task_id)
            .order_by(LyricsRevision.created_at.desc())
            .limit(1)
        )
        subtitle_style = _load_task_subtitle_style(ctx.storage_root, task_id)
        final_video = (
            _burn_lyrics_subtitles(
                out_file, list(latest_lyrics.lines or []), workdir, style_cfg=subtitle_style
            )
            if latest_lyrics and latest_lyrics.lines
            else out_file
        )
        asset = register_asset_file(
            session,
            ctx.storage_root,
            final_video,
            f"{task_name}-{mode}.mp4",
            kind="video",
            source="task_output",
        )
        task = session.get(Task, task_id)
        if task is not None:
            task.status = TaskStatus.publish.value
        res_data = {
            "asset_id": asset.id,
            "video_id": result.get("video_id"),
            "mode": mode,
            "resolution": resolution,
            "duration_seconds": duration_seconds,
            "has_subtitles": final_video != out_file,
        }
        from .domain import Job

        job_row = session.get(Job, ctx.job_id)
        if job_row is not None:
            job_row.payload = {**(job_row.payload or {}), "result": res_data}
        session.flush()
        return res_data
