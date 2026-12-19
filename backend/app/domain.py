"""领域模型（M0 子集）。

对应技术方案第 5 节的对象中，M0 垂直骨架需要的部分：
Project、WorkflowRun/StepRun、Job/JobAttempt。
其余对象（Asset、LyricsRevision、Shot、Render 等）在后续里程碑加入。

约束（技术方案第 5 节）：
- 时间统一 UTC（naive 存储），界面层负责按用户时区展示。
- 媒体时间用整数毫秒（M0 暂无媒体对象）。
- 可编辑对象用 revision 乐观锁。
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    """统一以 naive UTC 存储；SQLite DateTime 不携带时区信息。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class ProjectStatus(str, enum.Enum):
    active = "active"
    archived = "archived"


class TaskStatus(str, enum.Enum):
    """任务 = 一次视频制作；状态即生成流水线阶段（任务中心口径）。"""

    audio_analysis = "audio_analysis"
    shot_breakdown = "shot_breakdown"
    video_generation = "video_generation"
    video_composition = "video_composition"
    subtitle_generation = "subtitle_generation"
    publish = "publish"
    completed = "completed"


class PipelineKind(str, enum.Enum):
    """按时长与参考音频自动划分的三条制作流水线。"""

    # ≤ 25s：不拆分镜头，直接生成单支完整视频
    direct_video = "direct_video"
    # > 25s 且有参考音频：音频分析 → 按音频切点分镜 → 逐镜头生成 → 合成
    audio_driven_mv = "audio_driven_mv"
    # > 25s 且无参考音频：按创作目标分镜 → 逐镜头生成 → 合成
    brief_driven_video = "brief_driven_video"


SHORT_VIDEO_THRESHOLD_SECONDS = 25

PIPELINE_STAGES: dict[str, list[str]] = {
    PipelineKind.direct_video.value: [
        TaskStatus.video_generation.value,
        TaskStatus.subtitle_generation.value,
        TaskStatus.publish.value,
        TaskStatus.completed.value,
    ],
    PipelineKind.audio_driven_mv.value: [
        TaskStatus.audio_analysis.value,
        TaskStatus.shot_breakdown.value,
        TaskStatus.video_generation.value,
        TaskStatus.video_composition.value,
        TaskStatus.subtitle_generation.value,
        TaskStatus.publish.value,
        TaskStatus.completed.value,
    ],
    PipelineKind.brief_driven_video.value: [
        TaskStatus.shot_breakdown.value,
        TaskStatus.video_generation.value,
        TaskStatus.video_composition.value,
        TaskStatus.subtitle_generation.value,
        TaskStatus.publish.value,
        TaskStatus.completed.value,
    ],
}


def resolve_pipeline(
    duration_seconds: int, reference_audio_asset_id: str | None
) -> tuple[PipelineKind, list[str]]:
    """根据任务总时长与是否有参考音频，确定所属流水线及有序阶段列表。"""
    if duration_seconds <= SHORT_VIDEO_THRESHOLD_SECONDS:
        kind = PipelineKind.direct_video
    elif reference_audio_asset_id:
        kind = PipelineKind.audio_driven_mv
    else:
        kind = PipelineKind.brief_driven_video
    return kind, PIPELINE_STAGES[kind.value]


class RunStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    needs_attention = "needs_attention"


class StepStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    skipped = "skipped"


class JobStatus(str, enum.Enum):
    """技术方案 7.1：queued → running → waiting_external → succeeded/failed/cancelled。

    cancel_requested 不是状态而是意图标记（布尔字段），stale 是独立的有效性标记（后续里程碑）。
    needs_attention 表达远端结果未知等需要人工核实的状态。
    """

    queued = "queued"
    running = "running"
    waiting_external = "waiting_external"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    needs_attention = "needs_attention"


class Project(Base):
    """项目只是素材与任务的分组容器：没有状态，状态属于 Task。"""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    # 封面图（素材 ID，可为空时前端显示占位）
    cover_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id"), nullable=True)
    # 乐观锁：每次更新 +1，客户端必须带回读取时的 revision
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    tasks: Mapped[list["Task"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Task.created_at"
    )


class Task(Base):
    """视频制作任务：一个项目下可有多个任务；参数对齐 MiniMax H3 视频生成 V2 API。"""

    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    # 流水线阶段（TaskStatus），由调度器/工作台推进
    status: Mapped[str] = mapped_column(String(20), default=TaskStatus.audio_analysis.value, index=True)

    # ---- MiniMax H3 生成参数（video-generation V2） ----
    # 参考图（role=reference_image，≤9 张，存角色参考图 ID）
    reference_image_ids: Mapped[list] = mapped_column(JSON, default=list)
    # 参考音频（role=reference_audio）
    reference_audio_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id"), nullable=True)
    # 参考视频（role=reference_video，≤3 段）
    reference_video_asset_ids: Mapped[list] = mapped_column(JSON, default=list)
    # 创作要求：简述视频生成目标；提示词为空时作为最终提示词使用
    brief: Mapped[str] = mapped_column(Text, default="")
    # 提示词（H3 text）：可手填或由大模型基于创作要求生成；为空时用创作要求
    prompt: Mapped[str] = mapped_column(Text, default="")
    # 模型：MiniMax-H3 | MiniMax-H3-Max 等
    model: Mapped[str] = mapped_column(String(50), default="MiniMax-H3")
    # 分辨率档位：480P | 768P | 2K
    resolution: Mapped[str] = mapped_column(String(10), default="768P")
    # 宽高比：adaptive | 21:9 | 16:9 | 4:3 | 1:1 | 3:4 | 9:16
    aspect_ratio: Mapped[str] = mapped_column(String(10), default="16:9")
    # 单镜头时长（秒，4–15）
    duration_seconds: Mapped[int] = mapped_column(Integer, default=10)
    # 迭代步数（每镜头生成迭代次数）
    iteration_steps: Mapped[int] = mapped_column(Integer, default=1)
    # 水印（H3 watermark 参数）
    watermark: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    project: Mapped[Project] = relationship(back_populates="tasks")


class WorkflowRun(Base):
    """一次业务运行（如一次模拟生成），与 Job 在同一事务内创建。"""

    __tablename__ = "workflow_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default=RunStatus.queued.value)
    # 不可变输入快照（参数、配置快照）；M0 仅存简单 dict
    input_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    steps: Mapped[list[StepRun]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="StepRun.seq"
    )
    jobs: Mapped[list[Job]] = relationship(back_populates="run")


class StepRun(Base):
    """工作流中的一个步骤；M0 的模拟运行只有一个步骤。"""

    __tablename__ = "step_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("workflow_runs.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default=StepStatus.pending.value)
    input_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    run: Mapped[WorkflowRun] = relationship(back_populates="steps")


class Job(Base):
    """Worker 领取与执行的持久化任务。"""

    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(50), index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("workflow_runs.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default=JobStatus.queued.value, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)

    # 调度字段：owner/租约/心跳/尝试次数
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 取消意图：API 置位，Worker 在步骤边界检查
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)

    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    run: Mapped[WorkflowRun | None] = relationship(back_populates="jobs")
    attempts: Mapped[list[JobAttempt]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="JobAttempt.attempt_no"
    )


class Asset(Base):
    """受管媒体素材。文件通过 ID 引用，前端不依赖服务器绝对路径。"""

    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(20), index=True)  # audio | video | image
    managed_path: Mapped[str] = mapped_column(String(500))  # 相对数据目录
    original_name: Mapped[str] = mapped_column(String(500))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    checksum: Mapped[str] = mapped_column(String(64), default="")
    media_info: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # ffprobe 结果
    source: Mapped[str] = mapped_column(String(30), default="upload")  # upload | douyin_import | generated
    source_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Character(Base):
    __tablename__ = "characters"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default=ProjectStatus.active.value)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    images: Mapped[list[CharacterImage]] = relationship(
        back_populates="character", cascade="all, delete-orphan", order_by="CharacterImage.created_at"
    )
    image_groups: Mapped[list[CharacterImageGroup]] = relationship(
        back_populates="character", cascade="all, delete-orphan", order_by="CharacterImageGroup.created_at"
    )


class CharacterImageGroup(Base):
    """角色参考图分组（如同一角色的舞台照 / 生活照分开管理）。"""

    __tablename__ = "character_image_groups"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    character_id: Mapped[str] = mapped_column(ForeignKey("characters.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    character: Mapped[Character] = relationship(back_populates="image_groups")
    images: Mapped[list[CharacterImage]] = relationship(back_populates="group")


class CharacterImage(Base):
    __tablename__ = "character_images"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    character_id: Mapped[str] = mapped_column(ForeignKey("characters.id"), index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    group_id: Mapped[str | None] = mapped_column(
        ForeignKey("character_image_groups.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(30), default="upload")  # upload | generated
    generation_job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    character: Mapped[Character] = relationship(back_populates="images")
    asset: Mapped[Asset] = relationship()
    group: Mapped[CharacterImageGroup | None] = relationship(back_populates="images")


class ImportRecord(Base):
    """多平台素材导入记录，保存区间及服务选择，支持部分成功重试。"""

    __tablename__ = "import_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(30), default="douyin")
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    url: Mapped[str] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|succeeded|partial|failed
    results: Mapped[list] = mapped_column(JSON, default=list)
    # 形如 [{"type": "video", "asset_id": "..."} 或 {"type": "video", "error": "..."}]
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ProviderConfig(Base):
    """服务配置：能力 + 适配器类型 + 连接配置 + 默认参数。"""

    __tablename__ = "provider_configs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    capability: Mapped[str] = mapped_column(String(30), index=True)
    adapter_type: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class AnalysisRevision(Base):
    __tablename__ = "analysis_revisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider_config_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict] = mapped_column(JSON, default=dict)  # duration_ms/sections/mood/tempo
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LyricsRevision(Base):
    """歌词版本：区分识别文本、时间对齐结果与人工修订。"""

    __tablename__ = "lyrics_revisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="manual")  # recognized | manual
    text: Mapped[str] = mapped_column(Text, default="")
    lines: Mapped[list] = mapped_column(JSON, default=list)  # [{start_ms,end_ms,text,word_times?}]
    alignment_precision: Mapped[str] = mapped_column(String(20), default="none")  # sentence|word|none
    source: Mapped[str] = mapped_column(String(50), default="manual")
    based_on_revision_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class StoryboardRevision(Base):
    __tablename__ = "storyboard_revisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | confirmed
    based_on: Mapped[dict] = mapped_column(JSON, default=dict)  # 输入指纹快照
    note: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    shots: Mapped[list[Shot]] = relationship(
        back_populates="storyboard", cascade="all, delete-orphan", order_by="Shot.seq"
    )


class Shot(Base):
    __tablename__ = "shots"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    storyboard_revision_id: Mapped[str] = mapped_column(ForeignKey("storyboard_revisions.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(Integer, default=0)
    end_ms: Mapped[int] = mapped_column(Integer, default=0)
    target_duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    start_frame: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_frame: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generation_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    drive_audio_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id"), nullable=True)
    audio_preparation: Mapped[dict] = mapped_column(JSON, default=dict)
    scene: Mapped[str] = mapped_column(Text, default="")
    character: Mapped[str | None] = mapped_column(String(200), nullable=True)
    action: Mapped[str] = mapped_column(Text, default="")
    camera: Mapped[str] = mapped_column(String(100), default="")
    emotion: Mapped[str] = mapped_column(String(100), default="")
    asset_refs: Mapped[list] = mapped_column(JSON, default=list)
    transition: Mapped[str] = mapped_column(String(30), default="cut")
    revision: Mapped[int] = mapped_column(Integer, default=1)

    storyboard: Mapped[StoryboardRevision] = relationship(back_populates="shots")


class PromptRevision(Base):
    """镜头提示词版本：内部结构 + 最终服务请求 + 修改来源。"""

    __tablename__ = "prompt_revisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    shot_id: Mapped[str] = mapped_column(ForeignKey("shots.id"), index=True)
    internal: Mapped[dict] = mapped_column(JSON, default=dict)
    final_request: Mapped[dict] = mapped_column(JSON, default=dict)
    adapter_type: Mapped[str] = mapped_column(String(50), default="")
    source: Mapped[str] = mapped_column(String(30), default="generated")  # generated | manual
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ShotOutput(Base):
    """镜头生成结果：候选版本 + 实际规格 + 输入指纹（stale 判定）。"""

    __tablename__ = "shot_outputs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    shot_id: Mapped[str] = mapped_column(ForeignKey("shots.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    external_task_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    provider_config_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    video_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id"), nullable=True)
    actual_info: Mapped[dict] = mapped_column(JSON, default=dict)  # 时长/分辨率/大小
    input_fingerprint: Mapped[str] = mapped_column(String(128), default="")
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|succeeded|failed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CompositionRevision(Base):
    """合成配置：所选镜头、时间轴、字幕样式与输出规格。"""

    __tablename__ = "composition_revisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    timeline: Mapped[list] = mapped_column(JSON, default=list)
    # [{shot_output_id, start_ms, end_ms, volume?}]
    subtitle_style: Mapped[dict] = mapped_column(JSON, default=dict)
    output_spec: Mapped[dict] = mapped_column(JSON, default=dict)  # width/height/fps
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Render(Base):
    __tablename__ = "renders"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    composition_revision_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    video_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id"), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    specs: Mapped[dict] = mapped_column(JSON, default=dict)
    # 渲染内部阶段：composition（视频合成）/ subtitles（字幕生成），
    # 值为 pending|running|succeeded|skipped|failed，供任务中心展示流水线阶段
    phases: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CheckReport(Base):
    """检查报告：自动规则集或人工检查，区分阻塞/提醒。"""

    __tablename__ = "check_reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    render_id: Mapped[str] = mapped_column(ForeignKey("renders.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # auto | manual
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    items: Mapped[list] = mapped_column(JSON, default=list)
    # [{code, level: block|warn|info, message, time_ms?, threshold?}]
    human_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PlatformAccount(Base):
    __tablename__ = "platform_accounts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    platform: Mapped[str] = mapped_column(String(30), default="douyin")
    name: Mapped[str] = mapped_column(String(200))
    identity: Mapped[str] = mapped_column(String(500), default="")
    auth_ref: Mapped[str] = mapped_column(String(500), default="")  # 凭据引用，不存密钥本身
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | expired | disabled
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PublishRun(Base):
    __tablename__ = "publish_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("platform_accounts.id"), index=True)
    render_id: Mapped[str] = mapped_column(ForeignKey("renders.id"), index=True)
    title: Mapped[str] = mapped_column(String(500), default="")
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|succeeded|failed|unknown
    platform_work_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    platform_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    output_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class JobAttempt(Base):
    """一次执行尝试；租约过期重跑或手动重试都会产生新记录。"""

    __tablename__ = "job_attempts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    attempt_no: Mapped[int] = mapped_column(Integer)
    worker_id: Mapped[str] = mapped_column(String(100))
    outcome: Mapped[str] = mapped_column(String(20), default="started")
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    job: Mapped[Job] = relationship(back_populates="attempts")
