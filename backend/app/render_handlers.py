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
    ProjectInput,
    PromptRevision,
    ProviderConfig,
    PublishRun,
    Render,
    Shot,
    ShotOutput,
    StoryboardRevision,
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

            project_input = session.scalar(
                select(ProjectInput)
                .join(StoryboardRevision, StoryboardRevision.project_id == ProjectInput.project_id)
                .where(StoryboardRevision.id == shot.storyboard_revision_id)
                .order_by(ProjectInput.revision.desc()).limit(1)
            )
            internal = _shot_internal(shot, project_input)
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

    external_id = provider.submit(final_request, workdir)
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
        project_id = composition.project_id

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
            segment_assets.append((seg, str(ctx.storage_root / asset.managed_path)))

        project_input = session.scalar(
            select(ProjectInput).where(ProjectInput.project_id == project_id)
            .order_by(ProjectInput.revision.desc()).limit(1)
        )
        audio_path = None
        if project_input and project_input.main_audio_asset_id:
            audio_asset = session.get(Asset, project_input.main_audio_asset_id)
            if audio_asset:
                audio_path = str(ctx.storage_root / audio_asset.managed_path)

        lyrics = session.scalar(
            select(LyricsRevision).where(LyricsRevision.project_id == project_id)
            .order_by(LyricsRevision.created_at.desc()).limit(1)
        )
        spec = composition.output_spec or {}
        style = composition.subtitle_style or {}

    # 阶段 B1：视频合成（裁剪/拼接/音轨；字幕烧录留给下一阶段）
    width = int(spec.get("width", 1280))
    height = int(spec.get("height", 720))
    fps = int(spec.get("fps", 30))

    render_dir = ctx.storage_root / "renders" / render_id
    render_dir.mkdir(parents=True, exist_ok=True)
    srt_path = render_dir / "subtitles.srt"

    use_subtitles = bool(style.get("enabled")) and lyrics is not None and bool(lyrics.lines)

    args: list[str] = []
    filter_parts: list[str] = []
    concat_labels: list[str] = []
    for i, (seg, path) in enumerate(segment_assets):
        args += ["-i", path]
        seg_start = int(seg.get("start_ms", 0))
        seg_end = int(seg.get("end_ms", 0))
        seg_dur = max(0.001, (seg_end - seg_start) / 1000)
        filter_parts.append(
            f"[{i}:v]trim=0:{seg_dur:.3f},setpts=PTS-STARTPTS,"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={fps}[v{i}]"
        )
        volume = seg.get("volume")
        if volume is not None:
            filter_parts.append(f"[v{i}]volume={float(volume)}[va{i}]")
            concat_labels.append(f"[va{i}]")
        else:
            concat_labels.append(f"[v{i}]")

    if audio_path is not None:
        args += ["-i", audio_path]
        audio_index = len(segment_assets)
    else:
        audio_index = None

    filter_parts.append("".join(concat_labels) + f"concat=n={len(segment_assets)}:v=1:a=0[vcat]")
    args += ["-filter_complex", ";".join(filter_parts), "-map", "[vcat]"]
    video_duration_ms = max(int(seg.get("end_ms", 0)) for seg, _ in segment_assets)
    if audio_index is not None:
        args += ["-map", f"{audio_index}:a"]
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    args += ["-c:a", "aac" if audio_index is not None else "none"]
    if payload.get("preview"):
        args += ["-t", f"{min(video_duration_ms, int(payload.get('preview_ms', 8000))) / 1000:.3f}"]
    else:
        args += ["-t", f"{video_duration_ms / 1000:.3f}"]

    base_path = render_dir / "base.mp4"
    out_path = render_dir / "final.mp4"
    try:
        _mark_phases(ctx.session_factory, render_id, composition="running")
        # 临时文件写入，校验成功后原子提交（技术方案 7.3）
        base_tmp = render_dir / "base.tmp.mp4"
        _run_ffmpeg(args + [str(base_tmp)], cwd=render_dir)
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
            _run_ffmpeg(sub_args + [str(out_path)], cwd=render_dir)
            _mark_phases(ctx.session_factory, render_id, subtitles="succeeded")
        else:
            base_path.replace(out_path)
            _mark_phases(ctx.session_factory, render_id, subtitles="skipped")

        try:
            info = media.probe_media(out_path)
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
