"""驱动音频的持久化与复用；耗时处理不占数据库事务。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import audio_processing as audio
from .domain import Asset, Shot, StoryboardRevision, Task
from .providers import ProviderError


def prepare_shot_audio(ctx, shot_id: str, capabilities: dict) -> dict:
    from .services_assets import register_asset_file
    with ctx.session_factory() as session:
        shot = session.get(Shot, shot_id)
        storyboard = session.get(StoryboardRevision, shot.storyboard_revision_id) if shot else None
        task = session.get(Task, storyboard.task_id) if storyboard else None
        if not shot or not task or not task.reference_audio_asset_id:
            raise ProviderError('镜头缺少原曲，无法准备驱动音频')
        source = session.get(Asset, task.reference_audio_asset_id)
        if not source:
            raise ProviderError('原曲素材不存在')
        start, end = audio.frame_span(shot.start_ms, shot.end_ms, shot.start_frame, shot.end_frame)
        seconds = audio.generation_seconds(end - start, capabilities, shot.generation_duration_seconds)
        source_path = ctx.storage_root / source.managed_path
        source_duration_ms = (source.media_info or {}).get('decoded_duration_ms')
        info = {'source_asset_id': source.id, 'source_checksum': source.checksum,
                'shot_id': shot.id, 'shot_revision': shot.revision, 'seq': shot.seq, 'algorithm': 'pcm32k-stereo-v1',
                'start_frame': start, 'end_frame': end, 'generation_seconds': seconds, 'fps': audio.FPS}
        fingerprint = hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()
        previous = shot.audio_preparation or {}
        existing = session.get(Asset, shot.drive_audio_asset_id) if shot.drive_audio_asset_id else None
        if previous.get('fingerprint') == fingerprint and existing and (ctx.storage_root / existing.managed_path).is_file():
            return {**previous, 'asset_id': existing.id, 'path': str(ctx.storage_root / existing.managed_path)}
    wav = ctx.storage_root / 'jobs' / ctx.job_id / 'audio' / f'{info["seq"]:02d}.wav'
    prepared = audio.prepare_clip(source_path, wav, start, end, seconds, cancel_check=ctx.cancel_check,
                                  source_duration_ms=source_duration_ms)
    with ctx.session_factory() as session:
        shot = session.get(Shot, shot_id)
        task = session.get(Task, task.id)
        if shot.revision != info['shot_revision'] or task.reference_audio_asset_id != info['source_asset_id']:
            raise ProviderError('准备音频期间分镜或原曲发生变化，请重新准备')
        asset = register_asset_file(session, ctx.storage_root, wav, wav.name, kind='audio',
                                    source='shot_audio', preserve_filename=True)
        info.update(prepared)
        info.update({'fingerprint': fingerprint, 'asset_id': asset.id, 'managed_path': asset.managed_path})
        asset.media_info = {**(asset.media_info or {}), 'audio_preparation': info}
        shot.start_frame, shot.end_frame = start, end
        shot.drive_audio_asset_id = asset.id
        shot.audio_preparation = info
    audio.write_json(wav.parent / f'{info["seq"]:02d}.json', info)
    return {**info, 'path': str(ctx.storage_root / asset.managed_path)}


def plan_draft(
    draft: list[dict],
    duration_ms: int,
    max_seconds: int,
    quiet_candidates: list[dict],
    min_seconds: int = 0,
) -> list[dict]:
    """将策划草案量化为连续帧区间：过长镜头分段、过短镜头合并（12s~20s）；安静点仅供切点参考。"""
    total = audio.audio_frames(duration_ms)
    if max_seconds < 1:
        raise ProviderError('视频服务的生成时长上限无效')
    maximum = max_seconds * audio.FPS
    minimum = max(0, min_seconds) * audio.FPS
    result = []
    cursor = 0
    for i, item in enumerate(draft):
        first = audio.ms_frame(int(item.get('start_ms', 0)))
        raw_end = audio.ms_frame(int(item.get('end_ms', 0)))
        if i == len(draft) - 1 and abs(raw_end - total) > 1:
            raise ProviderError('分镜草案未覆盖完整原曲')
        last = total if i == len(draft) - 1 else raw_end
        if first != cursor or last <= first or last > total:
            raise ProviderError('分镜草案有空隙、重叠或无效区间，请重新规划')
        while first < last:
            end = min(last, first + maximum)
            if end < last:
                low = max(first + minimum, int(first + maximum * 0.7))
                candidates = [p['frame'] for p in quiet_candidates if low <= p['frame'] <= end]
                if candidates:
                    end = max(candidates)
            result.append({**item, 'seq': len(result) + 1, 'start_frame': first, 'end_frame': end,
                           'start_ms': audio.frame_ms(first), 'end_ms': audio.frame_ms(end),
                           'target_duration_ms': audio.frame_ms(end - first)})
            first = end
        cursor = last
    if not result or cursor != total:
        raise ProviderError('分镜未覆盖完整原曲')

    # 合并过短镜头：当指定 min_seconds 且总时长超过 min_seconds 时，合并碎片镜头到 [min_seconds, max_seconds]
    if minimum > 0 and len(result) > 1:
        merged: list[dict] = []
        for seg in result:
            if not merged:
                merged.append(seg)
                continue
            prev = merged[-1]
            prev_len = prev['end_frame'] - prev['start_frame']
            seg_len = seg['end_frame'] - seg['start_frame']
            # 前一段太短，或当前段太短，且合并后不超过上限 → 直接合并
            if (prev_len < minimum or seg_len < minimum) and (prev_len + seg_len <= maximum):
                merged[-1] = {**prev, 'end_frame': seg['end_frame']}
            else:
                merged.append(seg)

        # 若最后一段仍短于下限且前面有段，尝试在两段之间重新均衡切点
        if len(merged) >= 2:
            last_seg = merged[-1]
            prev_seg = merged[-2]
            if (last_seg['end_frame'] - last_seg['start_frame']) < minimum:
                span = last_seg['end_frame'] - prev_seg['start_frame']
                if span <= maximum:
                    merged[-2] = {**prev_seg, 'end_frame': last_seg['end_frame']}
                    merged.pop()
                else:
                    mid = prev_seg['start_frame'] + span // 2
                    lo = max(prev_seg['start_frame'] + minimum, last_seg['end_frame'] - maximum)
                    hi = min(prev_seg['start_frame'] + maximum, last_seg['end_frame'] - minimum)
                    if lo <= hi:
                        cands = [p['frame'] for p in quiet_candidates if lo <= p['frame'] <= hi]
                        split = min(cands, key=lambda f: abs(f - mid)) if cands else mid
                        merged[-2] = {**prev_seg, 'end_frame': split}
                        merged[-1] = {**last_seg, 'start_frame': split}

        result = [
            {
                **seg,
                'seq': idx + 1,
                'start_ms': audio.frame_ms(seg['start_frame']),
                'end_ms': audio.frame_ms(seg['end_frame']),
                'target_duration_ms': audio.frame_ms(seg['end_frame'] - seg['start_frame']),
            }
            for idx, seg in enumerate(merged)
        ]

    return result
