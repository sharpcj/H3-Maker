"""适配器注册表：adapter_type → 工厂函数，以及按能力解析默认配置。

配置模型（技术方案第 8 节）：适配器类型 + 连接配置 + 模型 + 默认参数 + 能力配置。
第一期通过注册代码增加新适配器；不提供上传任意 Python 插件执行功能。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from .base import Capability, Provider, ProviderError

if TYPE_CHECKING:
    from ..domain import ProviderConfig

Factory = Callable[[dict], Provider]

_REGISTRY: dict[tuple[str, str], Factory] = {}


def register_adapter(capability: Capability, adapter_type: str) -> Callable[[Factory], Factory]:
    def decorator(factory: Factory) -> Factory:
        _REGISTRY[(capability.value, adapter_type)] = factory
        return factory

    return decorator


def build_provider(config_row: "ProviderConfig") -> Provider:
    key = (config_row.capability, config_row.adapter_type)
    factory = _REGISTRY.get(key)
    if factory is None:
        raise ProviderError(
            f"未注册的适配器: {config_row.adapter_type}（能力 {config_row.capability}）"
        )
    provider = factory(dict(config_row.config or {}))
    provider.validate_config(dict(config_row.config or {}))
    return provider


def get_provider(session: Session, capability: Capability, config_id: str | None = None) -> "ProviderConfig":
    """解析能力对应的服务配置：显式指定优先，否则取该能力默认配置。"""
    from ..domain import ProviderConfig

    if config_id:
        row = session.get(ProviderConfig, config_id)
        if row is None:
            raise ProviderError(f"服务配置不存在: {config_id}")
        return row
    row = session.scalar(
        select(ProviderConfig)
        .where(
            ProviderConfig.capability == capability.value,
            ProviderConfig.is_default.is_(True),
        )
        .limit(1)
    )
    if row is None:
        raise ProviderError(f"未配置默认服务: {capability.value}，请在设置中添加")
    return row


def registered_adapters() -> list[dict]:
    return [
        {"capability": cap, "adapter_type": adapter_type}
        for (cap, adapter_type) in sorted(_REGISTRY)
    ]
