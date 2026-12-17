"""本地音乐驱动流水线。所有时间轴采用 24 FPS 半开帧区间。"""
from __future__ import annotations

from array import array
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import wave

from . import media
from .jobs_registry import JobCancelled
from .media import MediaError

FPS = 24
SAMPLE_RATE = 32000


def run_local(command: list[str], *, cancel_check=lambda: False, timeout=1800, cwd=None):
    from .download_factory.bili_dl import terminate_tree
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=cwd)
        try:
            deadline = time.monotonic() + timeout
            while process.poll() is None:
                if cancel_check():
                    raise JobCancelled('本地音视频处理已取消')
                if time.monotonic() >= deadline:
                    raise MediaError('本地音视频处理超时')
                time.sleep(.05)
            if process.returncode:
                log.seek(0)
                detail = log.read()[-1500:].decode('utf-8', errors='replace')
                raise MediaError(f'本地音视频处理失败：{detail}')
        finally:
            if process.poll() is None:
                terminate_tree(process)


def ms_frame(ms: int) -> int:
    if ms < 0:
        raise MediaError('时间不能小于零')
    return (int(ms) * FPS + 500) // 1000


def frame_ms(frame: int) -> int:
    return (int(frame) * 1000 + FPS // 2) // FPS


def audio_frames(duration_ms: int) -> int:
    return (int(duration_ms) * FPS + 999) // 1000


def frame_span(start_ms, end_ms, start_frame=None, end_frame=None) -> tuple[int, int]:
    start = ms_frame(start_ms) if start_frame is None else int(start_frame)
    end = ms_frame(end_ms) if end_frame is None else int(end_frame)
    if start < 0 or end <= start:
        raise MediaError('镜头结束帧必须大于开始帧，且至少保留一帧')
    return start, end


def analyze_audio(path: Path, workdir: Path, *, window_seconds=.25, cancel_check=lambda: False) -> dict:
    if not math.isfinite(window_seconds) or not .02 <= window_seconds <= 2:
        raise MediaError('音量窗口必须在 0.02–2 秒之间')
    started = time.monotonic()
    metadata = media.probe_media(path)
    if not metadata.get('has_audio'):
        raise MediaError('源素材不包含音轨')
    workdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='audio-analysis-', dir=workdir) as tmp:
        decoded = Path(tmp) / 'mono.wav'
        run_local([media.ffmpeg_binary(), '-v', 'error', '-xerror', '-nostdin', '-y',
                   '-i', str(path), '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000',
                   '-c:a', 'pcm_s16le', str(decoded)], cancel_check=cancel_check)
        with wave.open(str(decoded), 'rb') as wav:
            total = wav.getnframes()
            if total == 0:
                raise MediaError('音频解码后没有有效样本')
            samples_per_window = max(round(window_seconds * 16000), math.ceil(total / 200000))
            points = []
            offset = 0
            square_sum = 0.0
            peak = 0
            while raw := wav.readframes(samples_per_window):
                if cancel_check():
                    raise JobCancelled('音量分析已取消')
                values = array('h', raw)
                if sys.byteorder != 'little':
                    values.byteswap()
                energy = sum(float(v) * v for v in values)
                square_sum += energy
                peak = max(peak, max(abs(v) for v in values))
                mean_square = energy / len(values) / (32768 ** 2)
                points.append({'start_ms': round(offset / 16),
                               'end_ms': round((offset + len(values)) / 16),
                               'mean_square': mean_square,
                               'dbfs': round(10 * math.log10(max(mean_square, 1e-12)), 2)})
                offset += len(values)
    threshold = sorted(p['dbfs'] for p in points)[int((len(points) - 1) * .2)]
    candidates = []
    for i in range(1, len(points) - 1):
        p = points[i]
        if p['dbfs'] <= threshold and p['dbfs'] <= min(points[i - 1]['dbfs'], points[i + 1]['dbfs']):
            center = (p['start_ms'] + p['end_ms']) // 2
            frame = ms_frame(center)
            if not candidates or frame - candidates[-1]['frame'] >= FPS // 2:
                candidates.append({'frame': frame, 'time_ms': frame_ms(frame), 'dbfs': p['dbfs']})
    duration_ms = round(total / 16)
    return {'duration_ms': duration_ms, 'total_frames': audio_frames(duration_ms), 'timeline_fps': FPS,
            'metadata': metadata, 'decode_check': {'passed': True, 'method': 'ffmpeg -xerror full decode'},
            'volume': {'window_seconds': samples_per_window / 16000, 'sample_rate': 16000,
                       'channels': 1, 'points': points, 'quiet_candidates': candidates,
                       'rms_dbfs': round(10 * math.log10(max(square_sum / total / (32768 ** 2), 1e-12)), 2),
                       'peak_dbfs': round(20 * math.log10(max(peak / 32768, 1e-6)), 2)},
            'notice': '音量仅供切点参考，未做人声分离、歌词识别、节拍或乐句边界判定。',
            'elapsed_seconds': round(time.monotonic() - started, 3)}


def generation_seconds(keep_frames: int, capabilities: dict, requested=None) -> int:
    minimum, maximum = capabilities.get('duration_range_ms', [1000, 15000])
    seconds = max(math.ceil(keep_frames / FPS), math.ceil(minimum / 1000)) if requested is None else int(requested)
    if seconds * FPS < keep_frames or not minimum <= seconds * 1000 <= maximum:
        raise MediaError('生成时长必须覆盖保留帧数并符合视频服务限制，请调整或拆分镜头')
    return seconds


def prepare_clip(source: Path, target: Path, start_frame: int, end_frame: int, seconds: int,
                 *, cancel_check=lambda: False, source_duration_ms=None) -> dict:
    started = time.monotonic()
    if end_frame <= start_frame or seconds * FPS < end_frame - start_frame:
        raise MediaError('驱动音频的生成时长不能短于镜头保留时长')
    metadata = media.probe_media(source)
    if source_duration_ms is not None:
        metadata['duration_ms'] = source_duration_ms
    total_frames = audio_frames(metadata.get('duration_ms') or 0)
    if start_frame < 0 or start_frame >= total_frames or end_frame > total_frames:
        raise MediaError('镜头帧范围超出原曲时长')
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp.wav')
    try:
        # 允许驱动时长越过下一镜头；只在原曲尾部不足时补静音。
        run_local([media.ffmpeg_binary(), '-v', 'error', '-xerror', '-nostdin', '-y',
                   '-i', str(source), '-map', '0:a:0', '-vn',
                   '-af', f'atrim=start={start_frame / FPS:.9f},asetpts=PTS-STARTPTS,aresample={SAMPLE_RATE},apad',
                   '-t', str(seconds), '-ar', str(SAMPLE_RATE), '-ac', '2', '-c:a', 'pcm_s16le', str(temporary)],
                  cancel_check=cancel_check)
        with wave.open(str(temporary), 'rb') as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) != (SAMPLE_RATE, 2, 2, seconds * SAMPLE_RATE):
                raise MediaError('驱动 WAV 规格或样本数量不符合要求')
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return {'fps': FPS, 'start_frame': start_frame, 'end_frame': end_frame,
            'keep_frames': end_frame - start_frame, 'generation_seconds': seconds,
            'sample_rate': SAMPLE_RATE, 'channels': 2, 'codec': 'pcm_s16le',
            'sample_count': seconds * SAMPLE_RATE,
            'padding_seconds': round(max(0, seconds - (metadata['duration_ms'] / 1000 - start_frame / FPS)), 6),
            'elapsed_seconds': round(time.monotonic() - started, 3)}


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp.json')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def video_frames(path: Path) -> dict:
    command = [media.ffprobe_binary(), '-v', 'error', '-count_frames', '-select_streams', 'v:0',
               '-show_entries', 'stream=nb_read_frames,avg_frame_rate,duration', '-of', 'json', str(path)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=True)
    streams = json.loads(result.stdout).get('streams') or []
    if not streams:
        raise MediaError('视频没有有效画面流')
    stream = streams[0]
    rate = media.parse_fps(stream.get('avg_frame_rate'))
    count = int(stream.get('nb_read_frames') or 0)
    if not rate or count <= 0:
        raise MediaError('无法确认视频实际帧数')
    return {'frame_count': count, 'fps': str(rate),
            'frames_at_24fps': math.floor(count * FPS / rate), 'duration_seconds': count / float(rate)}
