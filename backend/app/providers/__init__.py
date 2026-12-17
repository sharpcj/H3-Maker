"""服务适配器包：接口定义、模拟实现与注册表。"""

from .base import (  # noqa: F401
    AlignmentProvider,
    AudioAnalysisProvider,
    Capability,
    ImageProvider,
    LLMProvider,
    MediaImportAdapter,
    Provider,
    ProviderError,
    PublishAdapter,
    TranscriptionProvider,
    VideoProvider,
)
from . import mock as mock_providers  # noqa: F401  触发模拟适配器注册
from .registry import build_provider, get_provider, registered_adapters  # noqa: F401

from . import download_factory  # noqa: F401 注册真实多平台下载适配器

from . import local_audio  # noqa: F401
