"""默认服务配置种子：为每个能力提供一个 mock 默认配置（幂等）。

真实服务接入后在设置中新增配置并切换默认，mock 配置保留作契约测试。
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .domain import ProviderConfig

DEFAULT_PROVIDER_SEEDS: list[tuple[str, str, str]] = [
    ("image", "mock_image", "模拟图片生成"),
    ("llm", "mock_llm", "模拟大模型"),
    ("audio_analysis", "mock_audio_analysis", "模拟歌曲分析"),
    ("transcription", "mock_transcription", "模拟语音识别"),
    ("alignment", "mock_alignment", "模拟时间对齐"),
    ("video", "mock_video", "模拟视频生成"),
    ("media_import", "mock_media_import", "模拟抖音解析"),
    ("publish", "mock_publish", "模拟发布 CLI"),
]


def ensure_default_provider_configs(session: Session) -> int:
    created = 0
    for capability, adapter_type, name in DEFAULT_PROVIDER_SEEDS:
        exists = session.scalar(
            select(func.count()).select_from(ProviderConfig).where(
                ProviderConfig.capability == capability
            )
        )
        if exists:
            continue
        session.add(
            ProviderConfig(
                capability=capability,
                adapter_type=adapter_type,
                name=name,
                config={},
                is_default=True,
            )
        )
        created += 1
    return created
