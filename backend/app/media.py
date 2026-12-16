"""媒体工具：ffprobe 探测、校验和、范围请求响应。

子进程使用参数数组（不经过 shell），处理超时与平台差异（技术方案第 11 节）。
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import shutil
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

FFPROBE_TIMEOUT = 60


class MediaError(Exception):
    pass


def ffprobe_binary() -> str:
    path = shutil.which("ffprobe")
    if not path:
        raise MediaError("未找到 ffprobe，请安装 FFmpeg 并加入 PATH")
    return path


def ffmpeg_binary() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise MediaError("未找到 ffmpeg，请安装 FFmpeg 并加入 PATH")
    return path


def ffprobe_info(path: Path) -> dict:
    """返回 {format: {...}, streams: [...]}；失败抛 MediaError。"""
    cmd = [
        ffprobe_binary(),
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaError(f"ffprobe 超时: {path.name}") from exc
    if result.returncode != 0:
        raise MediaError(f"ffprobe 失败: {path.name}: {result.stderr.strip()[:500]}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MediaError(f"ffprobe 输出无法解析: {path.name}") from exc


def parse_fps(rate: str | None) -> Fraction | None:
    """帧率保留有理数（技术方案第 5 节）。"""
    if not rate or rate in ("0/0",):
        return None
    try:
        value = Fraction(rate)
        return value if value > 0 else None
    except (ValueError, ZeroDivisionError):
        return None


def probe_media(path: Path) -> dict:
    """提取素材可读取信息：时长(ms)、分辨率、帧率、音轨、格式等。"""
    info = ffprobe_info(path)
    fmt = info.get("format", {})
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration_ms: int | None = None
    if fmt.get("duration"):
        try:
            duration_ms = int(float(fmt["duration"]) * 1000)
        except (TypeError, ValueError):
            duration_ms = None
    if duration_ms is None and video and video.get("duration"):
        try:
            duration_ms = int(float(video["duration"]) * 1000)
        except (TypeError, ValueError):
            duration_ms = None

    media_info: dict = {
        "format_name": fmt.get("format_name"),
        "size_bytes": int(fmt.get("size_bytes") or path.stat().st_size),
        "duration_ms": duration_ms,
        "has_audio": audio is not None,
    }
    if video:
        media_info.update(
            {
                "width": video.get("width"),
                "height": video.get("height"),
                "fps": str(parse_fps(video.get("avg_frame_rate")) or ""),
                "codec_video": video.get("codec_name"),
            }
        )
    if audio:
        media_info.update(
            {
                "codec_audio": audio.get("codec_name"),
                "sample_rate": audio.get("sample_rate"),
                "channels": audio.get("channels"),
            }
        )
    return media_info


def classify_kind(filename: str, content_type: str | None = None) -> str:
    """按扩展名/MIME 判定素材类型。"""
    suffix = Path(filename).suffix.lower()
    by_ext = {
        ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".aac": "audio",
        ".flac": "audio", ".ogg": "audio",
        ".mp4": "video", ".mov": "video", ".mkv": "video", ".webm": "video", ".avi": "video",
        ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
        ".gif": "image",
    }
    if suffix in by_ext:
        return by_ext[suffix]
    if content_type:
        if content_type.startswith("audio/"):
            return "audio"
        if content_type.startswith("video/"):
            return "video"
        if content_type.startswith("image/"):
            return "image"
    raise MediaError(f"无法识别的文件类型: {filename}")


def sha256_stream(chunks: list[bytes]) -> str:
    digest = hashlib.sha256()
    for chunk in chunks:
        digest.update(chunk)
    return digest.hexdigest()


# ---------- 范围请求（媒体预览，技术方案第 9 节） ----------


@dataclass
class RangeSpec:
    start: int
    end: int  # 包含


def parse_range(header: str | None, total: int) -> RangeSpec | None:
    """解析单段 Range 头；不支持或多段时返回 None（整文件）。"""
    if not header or not header.startswith("bytes="):
        return None
    spec = header[6:].strip()
    if "," in spec:
        return None
    if "-" not in spec:
        return None
    start_text, end_text = spec.split("-", 1)
    try:
        if not start_text:
            if not end_text:
                return None
            length = int(end_text)
            start = max(total - length, 0)
            end = total - 1
        else:
            start = int(start_text)
            end = int(end_text) if end_text else total - 1
        end = min(end, total - 1)
        if start > end or start < 0:
            return None
        return RangeSpec(start, end)
    except ValueError:
        return None


def content_type_for(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"
