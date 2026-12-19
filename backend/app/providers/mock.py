"""模拟适配器实现（第一期契约验证与链路打通使用）。

真实服务接入时新增同接口的适配器并注册，不改动业务代码。
模拟实现不访问网络：图片用零依赖 PNG 生成，音视频用 FFmpeg 合成，
发布写本地结果文件。能力声明与真实服务对齐时以 capabilities() 为准。
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
import uuid
from pathlib import Path

from .base import Capability, ProviderError
from .registry import register_adapter

FFMPEG_TIMEOUT = 120


def _run_ffmpeg(args: list[str]) -> None:
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args],
        capture_output=True, text=True, timeout=FFMPEG_TIMEOUT, check=False,
    )
    if result.returncode != 0:
        raise ProviderError("FFmpeg 执行失败", result.stderr.strip()[:800])


def _color_for_seed(seed: int) -> str:
    hue_palette = ["0x1f3a5f", "0x5f1f3a", "0x2e5f1f", "0x5f4a1f", "0x3a1f5f", "0x1f5f5a"]
    return hue_palette[seed % len(hue_palette)]


def _probe(path: Path) -> dict:
    from ..media import probe_media

    return probe_media(path)


# ---------- 图片 ----------


class MockImageProvider:
    adapter_type = "mock_image"

    def __init__(self, config: dict) -> None:
        self.config = config

    def validate_config(self, config: dict) -> None:
        return None

    def capabilities(self) -> dict:
        return {
            "input_types": ["text"],
            "max_reference_images": 1,
            "aspects": ["16:9", "9:16", "1:1"],
            "sync": True,
        }

    def health_check(self) -> dict:
        return {"ok": True, "message": "mock 图片服务可用"}

    def generate(self, request: dict, workdir: Path) -> dict:
        from ..png_gen import render_png

        prompt = str(request.get("prompt", ""))
        seed = int(hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:8], 16)
        out = Path(workdir) / f"image-{uuid.uuid4().hex[:8]}.png"
        render_png(out, width=int(request.get("width", 512)), height=int(request.get("height", 512)), seed=seed)
        return {"path": str(out), "width": 512, "height": 512, "seed": seed}


# ---------- 大模型 ----------


class MockLLMProvider:
    adapter_type = "mock_llm"

    def __init__(self, config: dict) -> None:
        self.config = config

    def validate_config(self, config: dict) -> None:
        return None

    def capabilities(self) -> dict:
        return {"tasks": ["storyboard_draft", "prompt_generate"], "async": False}

    def health_check(self) -> dict:
        return {"ok": True, "message": "mock 大模型可用"}

    def complete(self, request: dict) -> dict:
        task = request.get("task")
        if task == "storyboard_draft":
            return self._storyboard_draft(request)
        if task == "prompt_generate":
            return self._prompt_generate(request)
        raise ProviderError(f"mock 大模型不支持的任务: {task}")

    def _prompt_generate(self, request: dict) -> dict:
        brief = str(request.get("brief") or "").strip()
        if not brief:
            raise ProviderError("生成提示词需要创作要求")
        model = str(request.get("model") or "").strip()
        segments = [brief.rstrip("。；;，, ")]
        ref_names = []
        for ref in request.get("references") or []:
            name = str(ref.get("name") or "").strip()
            if name:
                ref_names.append(name + ("（主参考）" if ref.get("primary") else ""))
        if ref_names:
            segments.append("保持" + "、".join(ref_names) + "的形象一致")
        if model:
            segments.append(f"适配 {model} 视频模型的画面风格")
        segments.append("构图稳定、主体突出、光影自然")
        return {"prompt": "；".join(segments), "note": "mock 大模型生成的提示词，可手动修改"}

    def _storyboard_draft(self, request: dict) -> dict:
        duration_ms = int(request.get("duration_ms") or 0)
        if duration_ms <= 0:
            raise ProviderError("分镜草案需要歌曲时长，请先完成歌曲分析")
        description = str(request.get("description") or "")
        character_names = request.get("characters") or []
        scenes = ["开场空镜", "主角登场", "副歌舞动", "情绪推进", "结尾定格"]
        cameras = ["推拉", "横移", "跟拍", "环绕", "固定"]
        emotions = ["平静", "期待", "热烈", "释放", "余韵"]

        shot_count = max(3, min(8, duration_ms // 4000 + 1))
        per = duration_ms // shot_count
        shots = []
        for i in range(shot_count):
            start = i * per
            end = duration_ms if i == shot_count - 1 else (i + 1) * per
            shots.append(
                {
                    "seq": i + 1,
                    "start_ms": start,
                    "end_ms": end,
                    "target_duration_ms": end - start,
                    "scene": f"{scenes[i % len(scenes)]}（{description[:20]}）" if description else scenes[i % len(scenes)],
                    "character": character_names[i % len(character_names)] if character_names else None,
                    "action": "随节奏律动",
                    "camera": cameras[i % len(cameras)],
                    "emotion": emotions[i % len(emotions)],
                    "asset_refs": [],
                    "transition": "cut" if i else "fade_in",
                }
            )
        return {"shots": shots, "note": "mock 大模型生成的分镜草案，需人工确认"}


# ---------- 歌曲分析 / 识别 / 对齐 ----------


class MockAudioAnalysisProvider:
    adapter_type = "mock_audio_analysis"

    def __init__(self, config: dict) -> None:
        self.config = config

    def validate_config(self, config: dict) -> None:
        return None

    def capabilities(self) -> dict:
        return {"sections": True, "mood": True, "tempo": True}

    def health_check(self) -> dict:
        return {"ok": True, "message": "mock 歌曲分析可用"}

    def analyze(self, audio_path, request: dict) -> dict:
        from ..media import probe_media

        info = _probe(Path(audio_path))
        duration = int(info.get("duration_ms") or 0)
        if duration <= 0:
            raise ProviderError("无法读取音频时长")
        moods = ["平静", "渐进", "热烈", "收束"]
        sections = []
        count = max(2, min(6, duration // 8000 + 1))
        per = duration // count
        for i in range(count):
            sections.append(
                {
                    "name": ["intro", "verse", "pre_chorus", "chorus", "bridge", "outro"][i % 6],
                    "start_ms": i * per,
                    "end_ms": duration if i == count - 1 else (i + 1) * per,
                    "mood": moods[i % len(moods)],
                }
            )
        return {"duration_ms": duration, "sections": sections, "tempo_bpm": 96 + (duration % 30)}


SAMPLE_LYRICS = [
    "夜色落在窗前 风轻轻翻动思念",
    "把心跳写成旋律 唱给你听一遍",
    "霓虹闪烁的街 我们曾经走过",
    "每一个节拍都是 对你的诉说",
]


class MockTranscriptionProvider:
    adapter_type = "mock_transcription"

    def __init__(self, config: dict) -> None:
        self.config = config

    def validate_config(self, config: dict) -> None:
        return None

    def capabilities(self) -> dict:
        return {"languages": ["zh", "en"], "precision": "sentence"}

    def health_check(self) -> dict:
        return {"ok": True, "message": "mock 语音识别可用"}

    def transcribe(self, audio_path, request: dict) -> dict:
        from ..media import probe_media

        info = _probe(Path(audio_path))
        duration = int(info.get("duration_ms") or 30000)
        lines = _spread_lines(SAMPLE_LYRICS, duration)
        return {"lines": lines, "precision": "sentence", "source": "mock"}


class MockAlignmentProvider:
    adapter_type = "mock_alignment"

    def __init__(self, config: dict) -> None:
        self.config = config

    def validate_config(self, config: dict) -> None:
        return None

    def capabilities(self) -> dict:
        return {"precision": ["sentence", "word"]}

    def health_check(self) -> dict:
        return {"ok": True, "message": "mock 对齐可用"}

    def align(self, audio_path, text: str, request: dict) -> dict:
        from ..media import probe_media

        info = _probe(Path(audio_path))
        duration = int(info.get("duration_ms") or 30000)
        raw_lines = [line.strip() for line in str(text).splitlines() if line.strip()]
        if not raw_lines:
            raise ProviderError("歌词文本为空")
        lines = _spread_lines(raw_lines, duration)
        precision = "sentence"
        if request.get("word_level"):
            for line in lines:
                chars = list(line["text"])
                step = (line["end_ms"] - line["start_ms"]) / max(len(chars), 1)
                line["word_times"] = [
                    {"char": ch, "start_ms": int(line["start_ms"] + i * step), "end_ms": int(line["start_ms"] + (i + 1) * step)}
                    for i, ch in enumerate(chars)
                ]
            precision = "word"
        return {"lines": lines, "precision": precision, "source": "mock"}


def _spread_lines(texts: list[str], duration_ms: int) -> list[dict]:
    per = duration_ms // max(len(texts), 1)
    lines = []
    for i, text in enumerate(texts):
        start = i * per
        end = duration_ms if i == len(texts) - 1 else (i + 1) * per
        lines.append({"start_ms": start, "end_ms": end, "text": text})
    return lines


# ---------- 媒体导入（抖音链接模拟） ----------


class MockMediaImportAdapter:
    adapter_type = "mock_media_import"

    def __init__(self, config: dict) -> None:
        self.config = config

    def validate_config(self, config: dict) -> None:
        return None

    def capabilities(self) -> dict:
        return {"outputs": ["video", "audio"]}

    def health_check(self) -> dict:
        return {"ok": True, "message": "mock 抖音解析可用"}

    def parse(self, url: str, workdir: Path) -> dict:
        workdir = Path(workdir)
        workdir.mkdir(parents=True, exist_ok=True)
        result: dict = {"errors": []}

        fail_video = "failvideo" in url
        fail_audio = "failaudio" in url

        if not fail_audio:
            audio_path = workdir / "imported_audio.wav"
            _run_ffmpeg([
                "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
                "-ac", "2", "-ar", "44100", str(audio_path),
            ])
            result["audio"] = {"path": str(audio_path), "media_info": _probe(audio_path)}
        else:
            result["errors"].append({"type": "audio", "error": "模拟解析失败：音频接口超时"})

        if not fail_video:
            video_path = workdir / "imported_video.mp4"
            _run_ffmpeg([
                "-f", "lavfi", "-i", f"color=c={_color_for_seed(len(url))}:s=640x360:r=30:d=6",
                "-f", "lavfi", "-i", "sine=frequency=330:duration=6",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                str(video_path),
            ])
            result["video"] = {"path": str(video_path), "media_info": _probe(video_path)}
        else:
            result["errors"].append({"type": "video", "error": "模拟解析失败：视频链接已失效"})
        return result


# ---------- 视频生成 ----------


class MockVideoProvider:
    adapter_type = "mock_video"

    def __init__(self, config: dict) -> None:
        self.config = config
        self._requests: dict[str, dict] = {}

    def validate_config(self, config: dict) -> None:
        return None

    def capabilities(self) -> dict:
        return {
            "input_types": ["text", "reference_image", "reference_audio"],
            "max_reference_images": 1,
            "aspects": ["16:9", "9:16", "1:1"],
            "duration_range_ms": [1000, 15000],
            "async": True,
            "cancel": False,
            "idempotency": False,
        }

    def health_check(self) -> dict:
        return {"ok": True, "message": "mock 视频服务可用"}

    def build_request(self, internal_shot: dict) -> dict:
        """内部结构化分镜 → 服务协议请求（真实适配器在此转换）。"""
        duration_ms = int(internal_shot.get("target_duration_ms") or 4000)
        return {
            "prompt": " | ".join(
                filter(
                    None,
                    [
                        internal_shot.get("scene"),
                        internal_shot.get("character"),
                        internal_shot.get("action"),
                        f"运镜:{internal_shot.get('camera')}",
                        f"情绪:{internal_shot.get('emotion')}",
                    ],
                )
            ),
            "duration_ms": max(1000, min(duration_ms, 15000)),
            "aspect": internal_shot.get("aspect", "16:9"),
            "reference_image": internal_shot.get("reference_image"),
        }

    def submit(self, request: dict, workdir: Path) -> str:
        external_id = f"mock-video-{uuid.uuid4().hex[:10]}"
        self._requests[external_id] = {"request": request, "workdir": str(workdir), "done": False}
        return external_id

    def query(self, external_id: str) -> dict:
        entry = self._requests.get(external_id)
        if entry is None:
            return {"state": "failed", "message": "外部任务不存在"}
        if entry["done"]:
            return {"state": "succeeded", "progress": 100}
        # 模拟远端渲染耗时
        time.sleep(0.2)
        entry["done"] = True
        return {"state": "succeeded", "progress": 100}

    def cancel(self, external_id: str) -> bool:
        return False

    def fetch_result(self, external_id: str) -> dict:
        entry = self._requests.get(external_id)
        if entry is None:
            raise ProviderError("外部任务不存在")
        request = entry["request"]
        workdir = Path(entry["workdir"])
        workdir.mkdir(parents=True, exist_ok=True)
        seed = int(hashlib.sha256(str(request.get("prompt", "")).encode()).hexdigest()[:6], 16)
        duration_s = max(1, request.get("duration_ms", 4000) / 1000)
        size = "1280x720" if request.get("aspect", "16:9") == "16:9" else "720x1280"
        out = workdir / f"clip-{uuid.uuid4().hex[:8]}.mp4"
        args = ["-f", "lavfi", "-i", f"color=c={_color_for_seed(seed)}:s={size}:r=24:d={duration_s:.2f}"]
        reference_audio = request.get('reference_audio', {}).get('path')
        if reference_audio:
            args += ['-i', reference_audio]
        else:
            args += ['-f', 'lavfi', '-i', f'sine=frequency=440:duration={duration_s:.2f}']
        _run_ffmpeg(args + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)])
        info = _probe(out)
        return {
            "path": str(out),
            "width": info.get("width"),
            "height": info.get("height"),
            "duration_ms": info.get("duration_ms"),
        }


# ---------- 发布 ----------


class MockPublishAdapter:
    adapter_type = "mock_publish"

    def __init__(self, config: dict) -> None:
        self.config = config

    def validate_config(self, config: dict) -> None:
        return None

    def capabilities(self) -> dict:
        return {"fields": ["title"], "async": False}

    def health_check(self) -> dict:
        return {"ok": True, "message": "mock 发布 CLI 可用"}

    def publish(self, request: dict, workdir: Path) -> dict:
        workdir = Path(workdir)
        workdir.mkdir(parents=True, exist_ok=True)
        work_id = f"mock-work-{uuid.uuid4().hex[:8]}"
        summary = {
            "platform_work_id": work_id,
            "url": f"https://mock.douyin.example/work/{work_id}",
            "title": request.get("title"),
            "account": request.get("account_name"),
            "render": request.get("render_id"),
            "published_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        (workdir / f"publish-{work_id}.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return {"platform_work_id": work_id, "url": summary["url"], "output_summary": summary}


# ---------- 注册 ----------

register_adapter(Capability.image, "mock_image")(MockImageProvider)
register_adapter(Capability.llm, "mock_llm")(MockLLMProvider)
register_adapter(Capability.audio_analysis, "mock_audio_analysis")(MockAudioAnalysisProvider)
register_adapter(Capability.transcription, "mock_transcription")(MockTranscriptionProvider)
register_adapter(Capability.alignment, "mock_alignment")(MockAlignmentProvider)
register_adapter(Capability.media_import, "mock_media_import")(MockMediaImportAdapter)
register_adapter(Capability.video, "mock_video")(MockVideoProvider)
register_adapter(Capability.publish, "mock_publish")(MockPublishAdapter)
