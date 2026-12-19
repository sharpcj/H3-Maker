"""调度 Worker：任务领取、租约、心跳、并发槽、取消与恢复（技术方案 7.2）。

设计要点：
- 单个调度 Worker；API 与 Worker 通过 SQLite 任务表交互。
- 领取在单个短事务内完成（UPDATE ... WHERE status='queued' 条件更新），
  避免把排队任务交给不满足条件的 Worker。
- 长任务由独立心跳线程定期续租约；租约过期后进入恢复判定，
  仅对可证明幂等的本地任务重新入队，其余标记 needs_attention。
- 取消是意图标记：API 置位 cancel_requested，Worker 在阶段边界检查。
"""

from __future__ import annotations

import logging
import os
import platform
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .config import Settings
from .db import Database
from .domain import Job, JobAttempt, JobStatus, RunStatus, StepRun, StepStatus, utcnow
from .jobs_registry import JobCancelled, JobContext, get_handler, is_idempotent_local

logger = logging.getLogger(__name__)

TERMINAL_JOB_STATUSES = (
    JobStatus.succeeded.value,
    JobStatus.failed.value,
    JobStatus.cancelled.value,
)


def default_worker_id() -> str:
    explicit = os.environ.get("H3MAKER_WORKER_ID")
    if explicit:
        return explicit
    host = socket.gethostname() or "localhost"
    return f"{host}-{platform.system()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"


class JobScheduler:
    def __init__(self, db: Database, settings: Settings, worker_id: str | None = None) -> None:
        self.db = db
        self.settings = settings
        self.worker_id = worker_id or default_worker_id()
        self._stop = threading.Event()
        self._in_flight: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(
            max_workers=settings.worker_max_concurrent_jobs, thread_name_prefix="job"
        )

    # ---------- 生命周期 ----------

    def run_forever(self) -> None:
        self.recover_expired_leases()
        last_heartbeat = time.monotonic()
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:  # 调度循环自身异常不应终止进程
                logger.exception("调度循环异常，继续运行")
            # 长任务定期续租约，避免执行中被租约恢复误判（技术方案 7.2）
            now = time.monotonic()
            if now - last_heartbeat >= self.settings.worker_heartbeat_interval:
                try:
                    self.heartbeat_once()
                except Exception:
                    logger.exception("心跳更新异常")
                last_heartbeat = now
            self._stop.wait(self.settings.worker_poll_interval)
        self._wait_in_flight()

    def stop(self) -> None:
        self._stop.set()

    def run_once(self) -> int:
        """执行一轮：恢复过期租约 → 领取可执行任务 → 提交线程池。返回本轮领取数。"""
        self.recover_expired_leases()
        acquired = self._claim_available()
        for job_id in acquired:
            self._submit(job_id)
        return len(acquired)

    def _wait_in_flight(self) -> None:
        for thread in list(self._in_flight.values()):
            thread.join(timeout=30)

    # ---------- 领取 ----------

    def _active_count(self, session: Session) -> int:
        return session.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.status.in_([JobStatus.running.value, JobStatus.waiting_external.value]))
        ) or 0

    def _claim_available(self) -> list[str]:
        """原子领取任务：空闲槽位数个排队任务置为 running 并写入 owner/租约。"""
        with self.db.session() as session:
            free = self.settings.worker_max_concurrent_jobs - self._active_count(session)
            if free <= 0:
                return []
            rows = session.execute(
                select(Job.id)
                .where(Job.status == JobStatus.queued.value)
                .order_by(Job.priority.desc(), Job.created_at.asc())
                .limit(free)
            ).all()
            claimed: list[str] = []
            now = utcnow()
            lease_until = now + timedelta(seconds=self.settings.worker_lease_seconds)
            for (job_id,) in rows:
                result = session.execute(
                    update(Job)
                    .where(
                        Job.id == job_id,
                        # 条件更新保证即使出现多调度器也不会重复领取
                        Job.status == JobStatus.queued.value,
                        Job.cancel_requested.is_(False),
                    )
                    .values(
                        status=JobStatus.running.value,
                        owner=self.worker_id,
                        lease_expires_at=lease_until,
                        attempt=Job.attempt + 1,
                        heartbeat_at=now,
                        started_at=now,
                    )
                )
                if result.rowcount == 1:
                    claimed.append(job_id)
            return claimed

    def _submit(self, job_id: str) -> None:
        thread = threading.Thread(
            target=self._execute_guarded, args=(job_id,), name=f"exec-{job_id[:8]}", daemon=True
        )
        with self._lock:
            self._in_flight[job_id] = thread
        thread.start()

    # ---------- 执行 ----------

    def _execute_guarded(self, job_id: str) -> None:
        try:
            self._execute(job_id)
        except Exception:
            logger.exception("任务执行异常: %s", job_id)
        finally:
            with self._lock:
                self._in_flight.pop(job_id, None)

    def _execute(self, job_id: str) -> None:
        with self.db.session() as session:
            job = session.get(Job, job_id)
            if job is None or job.status != JobStatus.running.value:
                return
            # 领取后、执行前被取消
            if job.cancel_requested:
                self._finish_cancelled(session, job)
                return
            attempt_no = job.attempt
            session.add(
                JobAttempt(
                    job_id=job.id,
                    attempt_no=attempt_no,
                    worker_id=self.worker_id,
                    outcome="started",
                )
            )
            run = job.run
            if run is not None:
                run.status = RunStatus.running.value
                for step in run.steps:
                    if step.status == StepStatus.pending.value:
                        step.status = StepStatus.running.value
                        step.started_at = utcnow()
                        break

            # 取消检查：独立短会话读取数据库中的最新标记（处理器在会话外执行）
            def cancel_check() -> bool:
                with self.db.session() as check_session:
                    flag = check_session.scalar(
                        select(Job.cancel_requested).where(Job.id == job_id)
                    )
                return bool(flag)

            ctx = JobContext(
                job_id=job.id,
                kind=job.kind,
                payload=dict(job.payload or {}),
                task_id=job.task_id,
                attempt_no=attempt_no,
                # 带提交语义的会话作用域（Database.session）；处理器退出 with 即提交
                session_factory=self.db.session,
                storage_root=self.settings.data_dir,
                cancel_check=cancel_check,
            )

        # 处理器在会话外执行（媒体处理不进事务，技术方案第 5 节约束）
        try:
            handler = get_handler(job.kind)
        except KeyError as exc:
            with self.db.session() as session:
                j = session.get(Job, job_id)
                if j is not None and j.status == JobStatus.running.value:
                    j.status = JobStatus.failed.value
                    j.error = str(exc)
                    j.owner = None
                    j.lease_expires_at = None
                    j.finished_at = utcnow()
                    self._close_attempt(session, j, "failed", str(exc))
                    self._settle_run(session, j, RunStatus.failed)
            return
        try:
            output = handler(ctx)
        except JobCancelled as exc:
            with self.db.session() as session:
                self._finish_cancelled(session, session.get(Job, job_id))
            logger.info("任务已取消: %s (%s)", job_id, exc)
            return
        except Exception as exc:
            logger.exception("任务失败: %s", job_id)
            with self.db.session() as session:
                j = session.get(Job, job_id)
                if j is not None and j.status == JobStatus.running.value:
                    from .pipeline import should_retry_pipeline_job

                    self._close_attempt(session, j, "failed", str(exc)[:2000])
                    if not j.cancel_requested and should_retry_pipeline_job(j):
                        logger.warning(
                            "流水线单步失败，自动重试 (job=%s, attempt=%s)", job_id, j.attempt
                        )
                        j.status = JobStatus.queued.value
                        j.error = f"重试中 ({type(exc).__name__}: {exc})"[:4000]
                        j.owner = None
                        j.lease_expires_at = None
                    else:
                        j.status = JobStatus.failed.value
                        j.error = f"{type(exc).__name__}: {exc}"[:4000]
                        j.owner = None
                        j.lease_expires_at = None
                        j.finished_at = utcnow()
                        self._settle_run(session, j, RunStatus.failed)
            return

        with self.db.session() as session:
            j = session.get(Job, job_id)
            if j is None:
                return
            if j.status == JobStatus.running.value:
                # 成功（或执行期间已请求取消则记为取消，避免覆盖用户意图）
                if j.cancel_requested:
                    self._finish_cancelled(session, j)
                else:
                    j.status = JobStatus.succeeded.value
                    j.error = None
                    j.owner = None
                    j.lease_expires_at = None
                    j.finished_at = utcnow()
                    self._close_attempt(session, j, "succeeded", None)
                    self._attach_output(session, j, output)
                    self._settle_run(session, j, RunStatus.succeeded)
                    # 处理器产出新产物后推进任务流水线阶段
                    from .pipeline import advance_pipeline_on_job_succeeded
                    from .services import refresh_task_status

                    refresh_task_status(session, j.task_id)
                    advance_pipeline_on_job_succeeded(session, j)

    def _attach_output(self, session: Session, job: Job, output: dict) -> None:
        if job.run is None:
            return
        for step in job.run.steps:
            if step.status == StepStatus.running.value:
                step.status = StepStatus.succeeded.value
                step.output = output
                step.finished_at = utcnow()
                break

    def _settle_run(self, session: Session, job: Job, run_status: RunStatus) -> None:
        if job.run is None:
            return
        run = job.run
        run.status = run_status.value
        run.finished_at = utcnow()
        for step in run.steps:
            if step.status in (StepStatus.running.value, StepStatus.pending.value):
                step.status = (
                    StepStatus.cancelled.value
                    if run_status == RunStatus.cancelled
                    else StepStatus.failed.value
                )
                step.finished_at = utcnow()

    def _finish_cancelled(self, session: Session, job: Job | None) -> None:
        if job is None:
            return
        job.status = JobStatus.cancelled.value
        job.owner = None
        job.lease_expires_at = None
        job.finished_at = utcnow()
        self._close_attempt(session, job, "cancelled", "收到取消请求")
        self._settle_run(session, job, RunStatus.cancelled)

    def _close_attempt(self, session: Session, job: Job, outcome: str, message: str | None) -> None:
        attempt = session.scalar(
            select(JobAttempt)
            .where(JobAttempt.job_id == job.id, JobAttempt.outcome == "started")
            .order_by(JobAttempt.attempt_no.desc())
            .limit(1)
        )
        if attempt is not None:
            attempt.outcome = outcome
            attempt.message = message
            attempt.finished_at = utcnow()

    # ---------- 心跳与恢复 ----------

    def heartbeat_once(self) -> int:
        """为本地仍在运行的任务续租约；返回更新条数。由 run_forever 或测试调用。"""
        now = utcnow()
        lease_until = now + timedelta(seconds=self.settings.worker_lease_seconds)
        with self.db.session() as session:
            result = session.execute(
                update(Job)
                .where(
                    Job.owner == self.worker_id,
                    Job.status.in_([JobStatus.running.value, JobStatus.waiting_external.value]),
                )
                .values(heartbeat_at=now, lease_expires_at=lease_until)
            )
            return result.rowcount or 0

    def recover_expired_leases(self) -> int:
        """租约过期恢复判定（技术方案 7.2/7.3）：
        - 幂等本地任务：重新入队（attempt 将在下次领取时递增）；
        - 其余：标记 needs_attention，等待人工核实，不自动重跑。"""
        now = utcnow()
        recovered = 0
        with self.db.session() as session:
            expired = session.execute(
                select(Job).where(
                    Job.status.in_([JobStatus.running.value, JobStatus.waiting_external.value]),
                    Job.lease_expires_at.isnot(None),
                    Job.lease_expires_at < now,
                )
            ).scalars().all()
            for job in expired:
                if is_idempotent_local(job.kind):
                    job.status = JobStatus.queued.value
                    job.owner = None
                    job.lease_expires_at = None
                    recovered += 1
                    logger.warning("租约过期，幂等任务重新入队: %s (attempt=%s)", job.id, job.attempt)
                else:
                    job.status = JobStatus.needs_attention.value
                    job.owner = None
                    job.lease_expires_at = None
                    job.error = (job.error or "") + "\n租约过期，远端结果未知，需人工核实"
                    recovered += 1
                    logger.warning("租约过期，任务需人工核实: %s", job.id)
        return recovered
