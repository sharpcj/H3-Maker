"""服务适配器接口（技术方案第 8 节）。

按能力定义 Protocol；接口不要求同步服务伪装成远端异步接口。
真实服务（MiniMax H3、抖音 CLI 等）在接入阶段实现这些接口，
第一期使用 mock 实现验证契约与链路。
"""

from __future__ import annotations

from enum import Enum
from typing import Protocol


class Capability(str, Enum):
    image = "image"
    llm = "llm"
    audio_analysis = "audio_analysis"
    transcription = "transcription"
    alignment = "alignment"
    video = "video"
    media_import = "media_import"
    publish = "publish"


class ProviderError(Exception):
    """适配器统一异常；message 面向用户，detail 面向日志。"""

    def __init__(self, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.detail = detail or message


class Provider(Protocol):
    """所有适配器公共接口。"""

    adapter_type: str

    def validate_config(self, config: dict) -> None:
        """校验连接配置；不合法时抛 ProviderError。"""
        ...

    def capabilities(self) -> dict:
        """能力声明：输入类型、参考图数量、画幅、时长范围、参数约束等。"""
        ...

    def health_check(self) -> dict:
        """返回 {ok: bool, message: str}。"""
        ...


class AsyncJobProvider(Provider, Protocol):
    """具备提交/查询/取消/取回结果生命周期的远端能力。"""

    def submit(self, request: dict, workdir) -> str:
        """提交外部任务，返回外部任务标识。提交前调用方需保存幂等键。"""
        ...

    def query(self, external_id: str) -> dict:
        """返回 {state: pending|running|succeeded|failed, progress?: int, message?}。"""
        ...

    def cancel(self, external_id: str) -> bool:
        """请求取消；不支持时返回 False，调用方记录远端可能继续运行。"""
        ...

    def fetch_result(self, external_id: str) -> dict:
        """取回结果；仅在 query 为 succeeded 后调用。"""
        ...


class ImageProvider(Provider, Protocol):
    def generate(self, request: dict, workdir) -> dict:
        """同步生成（本地服务）或 submit/query 模式由 AsyncJobProvider 扩展。
        返回 {path, width, height}。"""
        ...


class LLMProvider(Provider, Protocol):
    def complete(self, request: dict) -> dict:
        """返回内部类型化对象（如分镜草案），解析失败应抛 ProviderError。"""
        ...


class AudioAnalysisProvider(Provider, Protocol):
    def analyze(self, audio_path, request: dict) -> dict:
        """返回 {duration_ms, sections: [...], mood?, tempo?}。"""
        ...


class TranscriptionProvider(Provider, Protocol):
    def transcribe(self, audio_path, request: dict) -> dict:
        """返回 {lines: [{start_ms, end_ms, text}], precision}。"""
        ...


class AlignmentProvider(Provider, Protocol):
    def align(self, audio_path, text: str, request: dict) -> dict:
        """返回 {lines: [...], precision: sentence|word|none}。"""
        ...


class MediaImportAdapter(Provider, Protocol):
    def parse(self, url: str, workdir) -> dict:
        """返回 {video?: {path, media_info}, audio?: {path, media_info}, errors: [...]}。"""
        ...


class PublishAdapter(Provider, Protocol):
    def publish(self, request: dict, workdir) -> dict:
        """返回 {platform_work_id?, url?, output_summary}。"""
        ...


class VideoProvider(AsyncJobProvider, Protocol):
    def build_request(self, internal_shot: dict) -> dict:
        """内部镜头描述 → 目标服务提示词/参数；不得将自由文本视为已验证请求。"""
        ...
