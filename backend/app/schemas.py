"""API 请求/响应模型（Pydantic）。

统一约定（技术方案第 9 节）：
- 分页参数 page/page_size，响应带 total；
- 结构化错误 {code, message}（由 HTTPException detail 承载）；
- 耗时命令返回 202 + job_id + run_id。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    cover_asset_id: str = Field(min_length=1)


class ProjectUpdate(BaseModel):
    revision: int
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    cover_asset_id: str | None = None


class ProjectOut(BaseModel):
    id: str
    name: str
    description: str
    cover_asset_id: str | None
    revision: int
    created_at: datetime
    updated_at: datetime


class TaskCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    # ---- MiniMax H3 生成参数 ----
    reference_image_ids: list[str] = Field(default_factory=list, max_length=9)
    reference_audio_asset_id: str | None = None
    reference_video_asset_ids: list[str] = Field(default_factory=list, max_length=3)
    # 创作要求（简述视频目标）；提示词为空时作为最终提示词
    brief: str = Field(default="", max_length=7000)
    prompt: str = Field(default="", max_length=7000)
    model: str = Field(default="ref2va_fast", min_length=1, max_length=50)
    resolution: str = Field(default="1280x704", min_length=1, max_length=20)
    aspect_ratio: Literal["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = "16:9"
    duration_seconds: int = Field(default=10, ge=4, le=600)
    iteration_steps: int = Field(default=4, ge=1, le=20)
    watermark: bool = False
    subtitle_style: dict[str, Any] | None = None


class TaskUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    reference_image_ids: list[str] | None = Field(default=None, max_length=9)
    reference_audio_asset_id: str | None = None
    reference_video_asset_ids: list[str] | None = Field(default=None, max_length=3)
    brief: str | None = Field(default=None, max_length=7000)
    prompt: str | None = Field(default=None, max_length=7000)
    model: str | None = Field(default=None, min_length=1, max_length=50)
    resolution: str | None = Field(default=None, min_length=1, max_length=20)
    aspect_ratio: Literal["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] | None = None
    duration_seconds: int | None = Field(default=None, ge=4, le=600)
    iteration_steps: int | None = Field(default=None, ge=1, le=20)
    watermark: bool | None = None


class TaskOut(BaseModel):
    id: str
    project_id: str
    name: str
    status: str
    reference_image_ids: list[str]
    reference_audio_asset_id: str | None
    reference_video_asset_ids: list[str]
    brief: str = ""
    prompt: str
    model: str
    resolution: str
    aspect_ratio: str
    duration_seconds: int
    iteration_steps: int
    watermark: bool
    created_at: datetime
    updated_at: datetime


class PromptGenerate(BaseModel):
    """由大模型基于创作要求 + 模型 + 参考素材生成视频提示词。"""
    brief: str = Field(min_length=1, max_length=7000)
    model: str = Field(default="MiniMax-H3", max_length=50)
    reference_image_ids: list[str] = Field(default_factory=list, max_length=9)
    reference_audio_asset_id: str | None = None
    reference_video_asset_ids: list[str] = Field(default_factory=list, max_length=3)
    provider_config_id: str | None = None


class RunSubmit(BaseModel):
    kind: Literal["mock_generation"] = "mock_generation"
    input: dict[str, Any] = Field(default_factory=dict)


class StepRunOut(BaseModel):
    id: str
    seq: int
    name: str
    status: str
    output: dict[str, Any] | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class JobOut(BaseModel):
    id: str
    kind: str
    task_id: str | None
    run_id: str | None
    status: str
    attempt: int
    cancel_requested: bool
    error: str | None = None
    output: dict[str, Any] | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class RunOut(BaseModel):
    id: str
    task_id: str | None
    kind: str
    status: str
    input_snapshot: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None = None
    steps: list[StepRunOut] = []
    jobs: list[JobOut] = []


class RunAccepted(BaseModel):
    run_id: str
    job_id: str
    status: str


class PageMeta(BaseModel):
    total: int
    page: int
    page_size: int


class ProjectPage(BaseModel):
    items: list[ProjectOut]
    meta: PageMeta


class JobPage(BaseModel):
    items: list[JobOut]
    meta: PageMeta


class HealthOut(BaseModel):
    status: str
    app: str
    version: str
    db: str
    worker_kinds: list[str]


class CharacterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=8000)
    tags: list[str] = Field(default_factory=list)


class CharacterUpdate(BaseModel):
    revision: int
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    tags: list[str] | None = None
    status: Literal["active", "archived"] | None = None


class ImageGenerate(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    provider_config_id: str | None = None
    group_id: str | None = None


class AssetUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class CharacterGroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class CharacterGroupUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class CharacterImageUpdate(BaseModel):
    """参考图属性调整：目前仅支持移动分组（null 表示移出分组）。"""

    group_id: str | None = None


class CharacterGroupOrder(BaseModel):
    """分组拖拽排序：按新顺序提交该角色的全部分组 ID。"""

    group_ids: list[str] = Field(min_length=1)


class CharacterImageOrder(BaseModel):
    """组内图片拖拽排序：提交同一分组（null 为未分组）内的图片 ID 顺序。"""

    group_id: str | None = None
    image_ids: list[str] = Field(min_length=1)


class ImportCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    url: str = Field(min_length=1, max_length=2000)
    kind: Literal["auto", "douyin", "bilibili", "youtube"] = "auto"
    start: str | None = Field(default=None, max_length=32)
    end: str | None = Field(default=None, max_length=32)
    fast: bool = False
    page: int | None = Field(default=None, ge=1)
    provider_config_id: str | None = None


class LyricsCreate(BaseModel):
    text: str | None = Field(default=None, max_length=20000)
    word_level: bool = False
    provider_config_id: str | None = None


class LyricsRevise(BaseModel):
    text: str | None = None
    lines: list[dict] | None = None
    alignment_precision: Literal["sentence", "word", "none"] | None = None


class ShotUpdate(BaseModel):
    revision: int
    start_frame: int | None = Field(default=None, ge=0)
    end_frame: int | None = Field(default=None, ge=1)
    generation_duration_seconds: int | None = Field(default=None, ge=1, le=120)
    seq: int | None = Field(default=None, ge=1)
    start_ms: int | None = None
    end_ms: int | None = None
    target_duration_ms: int | None = None
    scene: str | None = None
    character: str | None = None
    action: str | None = None
    camera: str | None = None
    emotion: str | None = None
    transition: str | None = None


class StoryboardPatch(BaseModel):
    revision: int
    status: Literal["draft", "confirmed"] | None = None
    note: str | None = None


class PromptCreate(BaseModel):
    final_request: dict[str, Any]


class CompositionCreate(BaseModel):
    timeline: list[dict]
    subtitle_style: dict[str, Any] = Field(default_factory=dict)
    output_spec: dict[str, Any] = Field(default_factory=dict)


class RenderCreate(BaseModel):
    composition_revision_id: str
    preview: bool = False
    preview_ms: int = Field(default=8000, ge=1000, le=60000)


class ManualCheckCreate(BaseModel):
    items: list[dict]
    human_confirmed: bool = False


class PublishCreate(BaseModel):
    account_id: str
    title: str = Field(default="", max_length=500)


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    platform: str = "douyin"
    identity: str = Field(default="", max_length=500)
    auth_ref: str = Field(default="", max_length=500)


class AccountUpdate(BaseModel):
    name: str | None = None
    identity: str | None = None
    auth_ref: str | None = None
    status: Literal["active", "expired", "disabled"] | None = None


class ProviderConfigCreate(BaseModel):
    capability: Literal[
        "image", "llm", "audio_analysis", "transcription",
        "alignment", "video", "media_import", "publish",
    ]
    adapter_type: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    config: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False
