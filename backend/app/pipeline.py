"""声明式流水线协议与全自动编排引擎。

每条流水线由有序的 StageSpec 组成：
- 当前阶段 Job 成功后，自动推进 task.status 并投递下一阶段 Job，直至 completed；
- 单步失败时按 max_retries 自动重试（回到 queued），超过重试上限后标记 failed 并保留断点，
  用户修复环境后点「全部启动」直接从当前失败阶段断点续跑。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy.orm import Session

from .domain import Job, JobStatus, PipelineKind, Task, TaskStatus, resolve_pipeline

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StageSpec:
    stage: str
    job_kind: str | None
    max_retries: int = 2
    auto_advance: bool = True


PIPELINE_SPECS: dict[PipelineKind, list[StageSpec]] = {
    PipelineKind.direct_video: [
        StageSpec(stage=TaskStatus.video_generation.value, job_kind="direct_video_generation", max_retries=2),
        StageSpec(stage=TaskStatus.publish.value, job_kind=None, max_retries=0, auto_advance=False),
    ],
    PipelineKind.audio_driven_mv: [
        StageSpec(stage=TaskStatus.audio_analysis.value, job_kind="song_analysis", max_retries=2),
        StageSpec(stage=TaskStatus.shot_breakdown.value, job_kind="storyboard_generation", max_retries=2),
        StageSpec(stage=TaskStatus.subtitle_generation.value, job_kind="lyrics_transcribe", max_retries=2),
        StageSpec(stage=TaskStatus.video_generation.value, job_kind="direct_video_generation", max_retries=2),
        StageSpec(stage=TaskStatus.publish.value, job_kind=None, max_retries=0, auto_advance=False),
    ],
    PipelineKind.brief_driven_video: [
        StageSpec(stage=TaskStatus.shot_breakdown.value, job_kind="storyboard_generation", max_retries=2),
        StageSpec(stage=TaskStatus.video_generation.value, job_kind="direct_video_generation", max_retries=2),
        StageSpec(stage=TaskStatus.publish.value, job_kind=None, max_retries=0, auto_advance=False),
    ],
}


def get_pipeline_spec(task: Task) -> list[StageSpec]:
    kind, _ = resolve_pipeline(task.duration_seconds, task.reference_audio_asset_id)
    return PIPELINE_SPECS[kind]


def _make_stage_job(task: Task, spec: StageSpec) -> Job:
    return Job(
        kind=spec.job_kind,
        status=JobStatus.queued.value,
        payload={
            "task_id": task.id,
            "mode": task.model,
            "pipeline_auto": True,
            "pipeline_stage": spec.stage,
            "max_retries": spec.max_retries,
        },
        task_id=task.id,
    )


def enqueue_current_stage_job(session: Session, task: Task) -> Job | None:
    """按任务当前所处的 status 投递对应阶段的作业（支持断点续跑）。"""
    specs = get_pipeline_spec(task)
    if task.status == TaskStatus.completed.value:
        return None

    # 匹配当前状态对应的 StageSpec；若当前状态不在协议中则从第一阶段开始
    target: StageSpec | None = None
    for spec in specs:
        if spec.stage == task.status:
            target = spec
            break
    if target is None:
        target = specs[0]
        task.status = target.stage

    if target.job_kind is None:
        task.status = TaskStatus.completed.value
        return None

    job = _make_stage_job(task, target)
    session.add(job)
    session.flush()
    return job


def should_retry_pipeline_job(job: Job) -> bool:
    """单步失败时判断是否还有自动重试次数。"""
    payload = job.payload or {}
    if not payload.get("pipeline_auto"):
        return False
    max_retries = int(payload.get("max_retries", 2))
    # attempt=1 表示第 1 次执行失败，若 max_retries=2 则允许再试 2 次（共 3 次）
    return int(job.attempt or 1) <= max_retries


def advance_pipeline_on_job_succeeded(session: Session, job: Job) -> Job | None:
    """流水线作业成功后，自动推进任务状态并投递下一阶段作业。"""
    payload = job.payload or {}
    if not payload.get("pipeline_auto") or not job.task_id:
        return None

    task = session.get(Task, job.task_id)
    if task is None:
        return None

    specs = get_pipeline_spec(task)
    finished_stage = str(payload.get("pipeline_stage") or task.status)

    current_idx = -1
    for idx, spec in enumerate(specs):
        if spec.stage == finished_stage:
            current_idx = idx
            break
    if current_idx < 0 or current_idx + 1 >= len(specs):
        task.status = TaskStatus.completed.value
        session.flush()
        return None

    next_spec = specs[current_idx + 1]
    task.status = next_spec.stage
    if not next_spec.auto_advance or next_spec.job_kind is None:
        session.flush()
        logger.info("流水线自动阶段完成，停在 %s: task=%s", next_spec.stage, task.id)
        return None

    next_job = _make_stage_job(task, next_spec)
    session.add(next_job)
    session.flush()
    logger.info(
        "流水线自动推进: task=%s %s -> %s (job=%s, kind=%s)",
        task.id,
        finished_stage,
        next_spec.stage,
        next_job.id,
        next_job.kind,
    )
    return next_job
