"""默认服务配置种子：媒体导入使用 DownloadFactory，其他能力暂用 Mock（幂等）。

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
    # 升级旧安装：保留 Mock 配置用于测试，仅替换其默认媒体导入能力；不改用户自定义默认服务。
    real = session.scalar(select(ProviderConfig).where(
        ProviderConfig.capability == "media_import", ProviderConfig.adapter_type == "download_factory"))
    if real is None:
        real = ProviderConfig(capability="media_import", adapter_type="download_factory",
                              name="DownloadFactory · 抖音 / B站 / YouTube", config={}, is_default=False)
        session.add(real)
        session.flush()
        created += 1
        current = session.scalar(select(ProviderConfig).where(
            ProviderConfig.capability == "media_import", ProviderConfig.is_default.is_(True)))
        if current is None or current.adapter_type == "mock_media_import":
            if current:
                current.is_default = False
            real.is_default = True
    local = session.scalar(select(ProviderConfig).where(
        ProviderConfig.capability == "audio_analysis", ProviderConfig.adapter_type == "local_audio"))
    if local is None:
        local = ProviderConfig(capability="audio_analysis", adapter_type="local_audio",
                               name="本地音频信息与音量分析", config={}, is_default=False)
        session.add(local)
        session.flush()
        current = session.scalar(select(ProviderConfig).where(
            ProviderConfig.capability == "audio_analysis", ProviderConfig.is_default.is_(True)))
        if current is None or current.adapter_type == "mock_audio_analysis":
            if current:
                current.is_default = False
            local.is_default = True
        created += 1
    return created
