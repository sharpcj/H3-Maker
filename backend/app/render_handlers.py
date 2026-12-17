"""任务处理器（M3/M4）：镜头生成、合成渲染、自动检查、发布。"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from sqlalchemy import select

from . import media
from .domain import (
    Asset,
    CheckReport,
    CompositionRevision,
    LyricsRevision,
    PlatformAccount,
    PromptRevision,
    ProviderConfig,
    PublishRun,
    Render,
    Shot,
    ShotOutput,
    StoryboardRevision,
    Task,
    utcnow,
)
from .handlers import asset_path, shot_fingerprint
from .jobs_registry import JobCancelled, JobContext, register_handler
from .providers import Capability, ProviderError, build_provider, get_provider

FFMPEG_TIMEOUT = 600


def _run_ffmpeg(args: list[str], cwd: Path | None = None) -> None:
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args],
        capture_output=True, text=True, timeout=FFMPEG_TIMEOUT, cwd=cwd, check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip()[:800]
        raise ProviderError(f"FFmpeg 合成失败: {detail}", detail)


# ---------- M3：镜头生成 ----------


@register_handler("shot_generation", idempotent_local=True)
def shot_generation_handler(ctx: JobContext) -> dict:
    try:
        return _shot_generation_handler(ctx)
    except Exception as exc:
        with ctx.session_factory() as session:
            output = session.scalar(select(ShotOutput).where(ShotOutput.job_id == ctx.job_id))
            if output:
                output.status = 'cancelled' if isinstance(exc, JobCancelled) else 'failed'
                output.actual_info = {**(output.actual_info or {}), 'error': str(exc)}
        raise


def _shot_generation_handler(ctx: JobContext) -> dict:
    from .services_assets import register_asset_file

    payload = dict(ctx.payload)
    shot_id = payload.get("shot_id")

    # 阶段 A：校验与写入执行意图（短事务）
    with ctx.session_factory() as session:
        shot = session.get(Shot, shot_id) if shot_id else None
        if shot is None:
            raise ProviderError("镜头不存在")
        storyboard = session.get(StoryboardRevision, shot.storyboard_revision_id)
        if storyboard is None or storyboard.status != "confirmed":
            raise ProviderError("分镜尚未人工确认，不能生成镜头")

        config_row = get_provider(session, Capability.video, payload.get("provider_config_id"))
        provider_config_id = config_row.id

        prompt = session.scalar(
            select(PromptRevision).where(PromptRevision.shot_id == shot.id)
            .order_by(PromptRevision.revision.desc()).limit(1)
        )
        if prompt is None:
            from .handlers import _shot_internal

            task = session.get(Task, storyboard.task_id)
            internal = _shot_internal(shot, task)
            prompt = PromptRevision(
                shot_id=shot.id,
                internal=internal,
                final_request={},
                adapter_type=config_row.adapter_type,
                source="generated",
            )
            session.add(prompt)
            session.flush()
            prompt.final_request = _build_request_for(config_row, internal)

        output = ShotOutput(
            shot_id=shot.id,
            job_id=ctx.job_id,
            provider_config_snapshot={"id": provider_config_id, "adapter_type": config_row.adapter_type},
            input_fingerprint=shot_fingerprint(shot, prompt, provider_config_id),
            status="running",
        )
        session.add(output)
        session.flush()
        output_id = output.id
        final_request = dict(prompt.final_request or {})
        seq = shot.seq

    # 阶段 B：媒体处理（事务外）
    provider = _build_provider_by_id(ctx, provider_config_id)
    workdir = ctx.storage_root / "jobs" / ctx.job_id
    workdir.mkdir(parents=True, exist_ok=True)

    from .audio_workflow import prepare_shot_audio
    from . import audio_processing as audio
    prepared = prepare_shot_audio(ctx, shot_id, provider.capabilities())
    final_request.update({"audio": "forced", "duration_ms": prepared['generation_seconds'] * 1000,
                          "fps": audio.FPS, "reference_audio": {
                              "asset_id": prepared['asset_id'], "path": prepared['path'],
                              "sample_rate": 32000, "channels": 2},
                          "timeline": {key: prepared[key] for key in ('start_frame', 'end_frame', 'keep_frames', 'fps')}})
    with ctx.session_factory() as session:
        output = session.get(ShotOutput, output_id)
        output.actual_info = {"audio_preparation": {k: v for k, v in prepared.items() if k != 'path'},
                              "generation_request": final_request}
    external_id = provider.submit(final_request, workdir)
    with ctx.session_factory() as session:
        session.get(ShotOutput, output_id).external_task_id = external_id
    deadline = time.monotonic() + float(payload.get("max_wait_seconds", 180))
    state = "pending"
    query: dict = {}
    while time.monotonic() < deadline:
        if ctx.cancel_check():
            raise JobCancelled("镜头生成被取消")
        query = provider.query(external_id)
        state = query.get("state", "pending")
        if state in ("succeeded", "failed"):
            break
        time.sleep(0.3)
    if state not in ("succeeded", "failed"):
        raise ProviderError("镜头生成超时：外部任务结果未知，需核实", external_id)
    if state == "failed":
        raise ProviderError(query.get("message", "镜头生成失败"))
    result = provider.fetch_result(external_id)
    frame_info = audio.video_frames(Path(result['path']))
    if frame_info['frames_at_24fps'] < prepared['keep_frames']:
        raise ProviderError('生成视频帧数不足以覆盖分镜，请重新生成')

    # 阶段 C：登记产物与结果（短事务）
    with ctx.session_factory() as session:
        output = session.get(ShotOutput, output_id)
        if output is None:
            raise ProviderError("镜头输出记录不存在")
        output.external_task_id = external_id
        asset = register_asset_file(
            session, ctx.storage_root, Path(result["path"]),
            f"shot-{seq}.mp4", kind="video", source="generated",
        )
        output.video_asset_id = asset.id
        output.actual_info = {
            **(output.actual_info or {}), "frames": frame_info,
            "duration_ms": result.get("duration_ms"),
            "width": result.get("width"),
            "height": result.get("height"),
        }
        output.status = "succeeded"
        has_selected = session.scalar(
            select(ShotOutput).where(ShotOutput.shot_id == shot_id, ShotOutput.is_selected.is_(True))
        )
        if has_selected is None:
            output.is_selected = True
        session.flush()
        return {"shot_output_id": output.id, "asset_id": asset.id, "external_task_id": external_id}


def _build_provider_by_id(ctx: JobContext, config_id: str):
    with ctx.session_factory() as session:
        row = session.get(ProviderConfig, config_id)
        if row is None:
            raise ProviderError("服务配置不存在")
        return build_provider(row)


def _build_request_for(config_row, internal: dict) -> dict:
    return build_provider(config_row).build_request(internal)


# ---------- M3：合成渲染 ----------


def _srt_time(ms: int) -> str:
    ms = max(0, int(ms))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(lines: list[dict]) -> str:
    blocks = []
    for i, line in enumerate(lines, 1):
        blocks.append(
            f"{i}\n{_srt_time(line.get('start_ms', 0))} --> {_srt_time(line.get('end_ms', 0))}\n{line.get('text', '')}\n"
        )
    return "\n".join(blocks)


def _hex_to_ass_colour(hex_colour: str) -> str:
    value = str(hex_colour).lstrip("#")
    if len(value) != 6:
        return "&H00FFFFFF&"
    r, g, b = value[0:2], value[2:4], value[4:6]
    return f"&H{b}{g}{r}00&"


def _mark_phases(session_factory, render_id: str, **updates: str) -> None:
    """短事务更新渲染内部阶段（composition / subtitles），供任务中心展示流水线。"""
    with session_factory() as session:
        render = session.get(Render, render_id)
        if render is None:
            return
        phases = dict(render.phases or {})
        phases.update(updates)
        render.phases = phases
        session.flush()


def _mark_failed_render(session_factory, render_id: str, exc: BaseException) -> None:
    """渲染失败时把进行中的阶段标为 failed，并落渲染记录状态。"""
    with session_factory() as session:
        render = session.get(Render, render_id)
        if render is None:
            return
        phases = dict(render.phases or {})
        running = [key for key, value in phases.items() if value == "running"]
        if running:
            phases[running[-1]] = "failed"
        else:
            phases.setdefault("composition", "failed")
        render.phases = phases
        render.status = "failed"
        render.error = f"{type(exc).__name__}: {exc}"[:2000]
        render.finished_at = utcnow()
        session.flush()


@register_handler("composition_render", idempotent_local=True)
def composition_render_handler(ctx: JobContext) -> dict:
    try:
        return _composition_render_handler(ctx)
    except Exception as exc:
        _mark_failed_render(ctx.session_factory, ctx.payload.get('render_id'), exc)
        raise


def _composition_render_handler(ctx: JobContext) -> dict:
    from .services_assets import register_asset_file

    payload = dict(ctx.payload)

    # 阶段 A：读取合成配置（短事务）
    with ctx.session_factory() as session:
        composition = session.get(CompositionRevision, payload.get("composition_revision_id"))
        if composition is None:
            raise ProviderError("合成配置不存在")
        render = session.get(Render, payload.get("render_id"))
        if render is None:
            raise ProviderError("渲染记录不存在")
        render_id = render.id
        task_id = composition.task_id

        timeline = composition.timeline or []
        if not timeline:
            raise ProviderError("合成时间轴为空：请先选择镜头版本")

        segment_assets = []
        for seg in timeline:
            output = session.get(ShotOutput, seg.get("shot_output_id"))
            if output is None or output.video_asset_id is None:
                raise ProviderError("时间轴中存在未生成成功的镜头")
            asset = session.get(Asset, output.video_asset_id)
            if asset is None:
                raise ProviderError("镜头视频素材缺失")
            owner_shot = session.get(Shot, output.shot_id)
            owner_storyboard = session.get(StoryboardRevision, owner_shot.storyboard_revision_id) if owner_shot else None
            if not owner_storyboard or owner_storyboard.task_id != task_id:
                raise ProviderError('时间轴引用了其他任务的镜头')
            prepared = (output.actual_info or {}).get('audio_preparation')
            if prepared:
                from .audio_processing import frame_span
                first, last = frame_span(int(seg.get('start_ms', 0)), int(seg.get('end_ms', 0)),
                                         seg.get('start_frame'), seg.get('end_frame'))
                expected_source = (composition.output_spec or {}).get('source_audio_asset_id')
                if (prepared['start_frame'], prepared['end_frame']) != (first, last) or (expected_source and prepared['source_asset_id'] != expected_source):
                    raise ProviderError('镜头时间轴或原曲已改变，请重新生成对应镜头')
            segment_assets.append((seg, str(ctx.storage_root / asset.managed_path)))

        task = session.get(Task, task_id)
        audio_path = None
        source_audio_id = (composition.output_spec or {}).get('source_audio_asset_id') or (task.reference_audio_asset_id if task else None)
        if source_audio_id:
            audio_asset = session.get(Asset, source_audio_id)
            if audio_asset:
                audio_path = str(ctx.storage_root / audio_asset.managed_path)

        lyrics = session.scalar(
            select(LyricsRevision).where(LyricsRevision.task_id == task_id)
            .order_by(LyricsRevision.created_at.desc()).limit(1)
        )
        spec = composition.output_spec or {}
        style = composition.subtitle_style or {}

    # 阶段 B1：视频合成（裁剪/拼接/音轨；字幕烧录留给下一阶段）
    width = int(spec.get("width", 1280))
    height = int(spec.get("height", 720))
    from . import audio_processing as audio
    started = time.monotonic()
    fps = audio.FPS
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise ProviderError('合成宽高必须为正偶数')
    if not audio_path:
        raise ProviderError('MV 合成必须指定完整原曲音轨')
    source_info = media.probe_media(Path(audio_path))
    total_frames = audio.audio_frames((audio_asset.media_info or {}).get('decoded_duration_ms') or source_info.get('duration_ms') or 0)
    segment_assets.sort(key=lambda item: int(item[0].get('start_ms', 0)))
    render_dir = ctx.storage_root / 'renders' / render_id
    render_dir.mkdir(parents=True, exist_ok=True)
    srt_path = render_dir / 'subtitles.srt'
    use_subtitles = bool(style.get('enabled')) and lyrics is not None and bool(lyrics.lines)
    args = []
    filters = []
    labels = []
    records = []
    cursor = 0
    for i, (seg, path) in enumerate(segment_assets):
        first, last = audio.frame_span(int(seg.get('start_ms', 0)), int(seg.get('end_ms', 0)),
                                       seg.get('start_frame'), seg.get('end_frame'))
        if first != cursor:
            raise ProviderError(f'分镜时间轴存在空隙或重叠：期望第 {cursor} 帧，实际第 {first} 帧')
        if last > total_frames:
            raise ProviderError('分镜时间轴超出原曲时长')
        actual = audio.video_frames(Path(path))
        if actual['frames_at_24fps'] < last - first:
            raise ProviderError(f'镜头 {i + 1} 的实际画面帧数不足，请重新生成')
        args += ['-i', path]
        filters.append(f'[{i}:v]fps={fps},trim=start_frame=0:end_frame={last-first},setpts=PTS-STARTPTS,'
                       f'scale={width}:{height}:force_original_aspect_ratio=increase,'
                       f'crop={width}:{height},setsar=1,format=yuv420p[v{i}]')
        labels.append(f'[v{i}]')
        records.append({'shot_output_id': seg['shot_output_id'], 'start_frame': first, 'end_frame': last,
                        'keep_frames': last - first, 'source_video': actual})
        cursor = last
    if not payload.get('preview') and cursor != total_frames:
        raise ProviderError('完整 MV 的分镜必须覆盖原曲全长，请补齐镜头后合成')
    wanted_frames = min(cursor, max(1, audio.ms_frame(int(payload.get('preview_ms', 8000))))) if payload.get('preview') else cursor
    args += ['-i', audio_path]
    audio_index = len(segment_assets)
    filters.append(''.join(labels) + f'concat=n={len(labels)}:v=1:a=0[vcat]')
    fade_frames = min(6, wanted_frames // 2)
    if fade_frames:
        filters.append(f'[vcat]fade=t=in:start_frame=0:nb_frames={fade_frames},'
                       f'fade=t=out:start_frame={wanted_frames-fade_frames}:nb_frames={fade_frames}[picture]')
    else:
        filters.append('[vcat]null[picture]')
    args += ['-filter_complex', ';'.join(filters), '-map', '[picture]', '-map', f'{audio_index}:a:0',
             '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', str(fps), '-c:a', 'aac',
             '-t', f'{wanted_frames / fps:.9f}', '-movflags', '+faststart']
    video_duration_ms = audio.frame_ms(wanted_frames)

    base_path = render_dir / "base.mp4"
    out_path = render_dir / "final.mp4"
    try:
        _mark_phases(ctx.session_factory, render_id, composition="running")
        # 临时文件写入，校验成功后原子提交（技术方案 7.3）
        base_tmp = render_dir / "base.tmp.mp4"
        audio.run_local([media.ffmpeg_binary(), '-v', 'error', '-nostdin', '-y', *args, str(base_tmp)],
                        cancel_check=ctx.cancel_check)
        base_tmp.replace(base_path)
        _mark_phases(ctx.session_factory, render_id, composition="succeeded")

        # 阶段 B2：字幕生成（把 SRT 烧录进无字幕底片）
        if use_subtitles:
            srt_path.write_text(build_srt(lyrics.lines or []), encoding="utf-8")
            font_size = int(style.get("font_size", 24))
            font_name = str(style.get("font", "Sans")).replace("'", "")
            primary = _hex_to_ass_colour(style.get("color", "#FFFFFF"))
            # 第一期：按句显示（当前句即显示句）；逐字/高亮样式以样片验证后再扩展
            style_str = f"FontName={font_name},FontSize={font_size},PrimaryColour={primary}"
            sub_args = [
                "-i", str(base_path),
                "-filter_complex", f"[0:v]subtitles=subtitles.srt:force_style='{style_str}'[vsub]",
                "-map", "[vsub]",
            ]
            if audio_index is not None:
                sub_args += ["-map", "0:a", "-c:a", "copy"]
            else:
                sub_args += ["-an"]
            sub_args += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
            _mark_phases(ctx.session_factory, render_id, subtitles="running")
            audio.run_local([media.ffmpeg_binary(), '-v', 'error', '-nostdin', '-y', *sub_args, str(out_path)],
                            cancel_check=ctx.cancel_check, cwd=render_dir)
            _mark_phases(ctx.session_factory, render_id, subtitles="succeeded")
        else:
            base_path.replace(out_path)
            _mark_phases(ctx.session_factory, render_id, subtitles="skipped")

        try:
            info = media.probe_media(out_path)
            frame_check = audio.video_frames(out_path)
            if frame_check['frame_count'] != wanted_frames or frame_check['fps'] != '24':
                raise ProviderError('成片实际帧数或帧率与分镜时间轴不一致')
            audio.run_local([media.ffmpeg_binary(), '-v', 'error', '-xerror', '-nostdin', '-i', str(out_path),
                             '-f', 'null', '-'], cancel_check=ctx.cancel_check)
            final_audio = audio.analyze_audio(out_path, render_dir / 'checks', cancel_check=ctx.cancel_check)
            manifest = {'task_id': task_id, 'render_id': render_id, 'fps': fps, 'frame_count': wanted_frames,
                        'source_audio_asset_id': source_audio_id, 'source_checksum': audio_asset.checksum,
                        'source_audio_info': source_info, 'segments': records, 'decode_check': True,
                        'audio_volume': {k: final_audio['volume'][k] for k in ('rms_dbfs', 'peak_dbfs')},
                        'audio_source': 'original_song', 'segment_audio_discarded': True,
                        'audio_encoded_once': 'AAC; subtitle pass copies audio', 'frame_check': frame_check,
                        'elapsed_seconds': round(time.monotonic() - started, 3)}
            audio.write_json(render_dir / '分镜记录.json', manifest)
            audio.write_json(render_dir / '耗时记录.json', {'render_seconds': manifest['elapsed_seconds']})
        except media.MediaError as exc:
            raise ProviderError(f"成片校验失败: {exc}") from exc
    except Exception as exc:
        _mark_failed_render(ctx.session_factory, render_id, exc)
        raise

    # 阶段 C：登记成片（短事务）
    with ctx.session_factory() as session:
        render = session.get(Render, render_id)
        if render is None:
            raise ProviderError("渲染记录不存在")
        asset = register_asset_file(
            session, ctx.storage_root, out_path,
            f"render-{render_id}.mp4", kind="video", source="generated",
        )
        render.video_asset_id = asset.id
        render.duration_ms = info.get("duration_ms")
        render.specs = {
            "width": info.get("width"), "height": info.get("height"),
            "fps": info.get("fps"), "has_audio": info.get("has_audio"),
            "subtitle": use_subtitles, "preview": bool(payload.get("preview")),
            "frame_count": wanted_frames, "source_audio_asset_id": source_audio_id,
            "manifest_path": str((render_dir / '分镜记录.json').relative_to(ctx.storage_root)),
            "elapsed_seconds": manifest['elapsed_seconds'],
        }
        render.status = "succeeded"
        render.finished_at = utcnow()
        session.flush()
        return {"render_id": render.id, "asset_id": asset.id, "duration_ms": info.get("duration_ms")}


# ---------- M3：自动检查 ----------


@register_handler("auto_check", idempotent_local=True)
def auto_check_handler(ctx: JobContext) -> dict:
    payload = dict(ctx.payload)

    # 阶段 A：读取渲染信息
    with ctx.session_factory() as session:
        render = session.get(Render, payload.get("render_id"))
        if render is None:
            raise ProviderError("渲染记录不存在")
        render_id = render.id
        video_asset_id = render.video_asset_id
        composition_revision_id = render.composition_revision_id
        asset_rel_path = None
        if video_asset_id:
            asset = session.get(Asset, video_asset_id)
            if asset:
                asset_rel_path = asset.managed_path

    # 阶段 B：探测与规则计算（事务外）
    items: list[dict] = []
    thresholds = payload.get("thresholds") or {}
    warn_ratio = float(thresholds.get("duration_warn_ratio", 0.02))
    block_ratio = float(thresholds.get("duration_block_ratio", 0.10))

    timeline: list[dict] = []
    spec: dict = {}
    with ctx.session_factory() as session:
        if composition_revision_id:
            composition = session.get(CompositionRevision, composition_revision_id)
            if composition:
                timeline = composition.timeline or []
                spec = composition.output_spec or {}

    if asset_rel_path is None:
        items.append({"code": "no_output", "level": "block", "message": "成片文件缺失"})
    else:
        path = ctx.storage_root / asset_rel_path
        try:
            info = media.probe_media(path)
            from . import audio_processing as audio
            audio.run_local([media.ffmpeg_binary(), '-v', 'error', '-xerror', '-nostdin', '-i', str(path), '-f', 'null', '-'],
                            cancel_check=ctx.cancel_check)
            actual = audio.video_frames(path)
            if actual['fps'] != '24':
                items.append({'code': 'fps_mismatch', 'level': 'block', 'message': '成片帧率不是 24 FPS'})
            items.append({"code": "decodable", "level": "info", "message": "文件可解码"})
            if info.get("has_audio"):
                items.append({"code": "has_audio", "level": "info", "message": "包含音轨"})
            else:
                items.append({"code": "no_audio", "level": "warn", "message": "成片无音轨"})
            duration = int(info.get("duration_ms") or 0)

            if timeline:
                total = max((int(seg.get("end_ms", 0)) for seg in timeline), default=0)
                sorted_segs = sorted(timeline, key=lambda s: int(s.get("start_ms", 0)))
                prev_end = 0
                for seg in sorted_segs:
                    start = int(seg.get("start_ms", 0))
                    if start > prev_end + 1:
                        items.append({"code": "timeline_gap", "level": "warn", "message": f"时间轴空隙 {prev_end}→{start}ms", "time_ms": prev_end})
                    if start < prev_end:
                        items.append({"code": "timeline_overlap", "level": "warn", "message": f"时间轴重叠于 {start}ms", "time_ms": start})
                    prev_end = max(prev_end, int(seg.get("end_ms", 0)))
                if total > 0:
                    deviation = abs(duration - total) / total
                    level = "block" if deviation > block_ratio else ("warn" if deviation > warn_ratio else "info")
                    items.append({"code": "duration_deviation", "level": level, "message": f"成片时长 {duration}ms 与目标 {total}ms 偏差 {deviation:.1%}"})
                if spec.get("width") and info.get("width") and (int(info["width"]), int(info["height"])) != (int(spec["width"]), int(spec["height"])):
                    items.append({"code": "spec_mismatch", "level": "warn", "message": f"分辨率 {info.get('width')}x{info.get('height')} 与目标 {spec.get('width')}x{spec.get('height')} 不一致"})
        except media.MediaError as exc:
            items.append({"code": "decode_error", "level": "block", "message": f"无法解码: {exc}"})

    # 阶段 C：写入报告
    passed = not any(item["level"] == "block" for item in items)
    with ctx.session_factory() as session:
        report = CheckReport(render_id=render_id, kind="auto", passed=passed, items=items)
        session.add(report)
        session.flush()
        return {"check_report_id": report.id, "passed": passed, "items": items}


# ---------- M4：发布 ----------


@register_handler("publish", idempotent_local=False)
def publish_handler(ctx: JobContext) -> dict:
    with ctx.session_factory() as session:
        payload = dict(ctx.payload)
        run = session.get(PublishRun, payload.get("publish_id"))
        if run is None:
            raise ProviderError("发布记录不存在")
        account = session.get(PlatformAccount, run.account_id)
        render = session.get(Render, run.render_id)
        if account is None or render is None:
            raise ProviderError("账号或成片不存在")

        config_row = get_provider(session, Capability.publish, payload.get("provider_config_id"))
        provider = build_provider(config_row)

        render_path = None
        if render.video_asset_id:
            asset = session.get(Asset, render.video_asset_id)
            if asset:
                render_path = str(ctx.storage_root / asset.managed_path)

        workdir = ctx.storage_root / "jobs" / ctx.job_id
        result = provider.publish(
            {
                "title": run.title,
                "account_name": account.name,
                "account_identity": account.identity,
                "render_id": render.id,
                "render_path": render_path,
            },
            workdir,
        )
        run.status = "succeeded"
        run.platform_work_id = result.get("platform_work_id")
        run.platform_url = result.get("url")
        run.output_summary = result.get("output_summary")
        run.finished_at = utcnow()
        session.flush()
        return {"publish_id": run.id, "platform_work_id": run.platform_work_id}
