"""调度器测试：领取、执行、取消、租约恢复、心跳。"""

from __future__ import annotations

import time
from datetime import timedelta

from app import services
from app.domain import Job, JobStatus, RunStatus, StepStatus, utcnow
from app.jobs_registry import register_handler
from app.scheduler import JobScheduler


@register_handler("test_remote_kind")  # 非幂等本地任务：模拟有外部副作用
def _remote_handler(ctx) -> dict:
    return {"ok": True}


def _submit(app, kind="mock_generation", payload=None):
    with app.state.db.session() as session:
        from app.domain import Project

        project = Project(name="调度测试", goal="")
        session.add(project)
        session.flush()
        run, job = services.submit_run(session, project, kind, payload or {})
        return project.id, run.id, job.id


def test_run_once_executes_mock_job(app, scheduler, settings):
    from app.domain import WorkflowRun

    project_id, run_id, job_id = _submit(
        app, payload={"stages": 2, "stage_seconds": 0.05}
    )
    claimed = scheduler.run_once()
    assert claimed == 1
    scheduler._wait_in_flight()

    with app.state.db.session() as session:
        job = session.get(Job, job_id)
        assert job.status == JobStatus.succeeded.value
        assert job.attempt == 1
        run = session.get(WorkflowRun, run_id)
        assert run.status == RunStatus.succeeded.value
        assert all(s.status == StepStatus.succeeded.value for s in run.steps)

    artifact = settings.data_dir / "projects" / project_id / "mock-output" / f"{job_id}.json"
    assert artifact.is_file()


def test_cancel_during_execution(app, scheduler):
    # 多阶段慢任务：执行中置位取消标记，应在下一个阶段边界停止
    _, _, job_id = _submit(app, payload={"stages": 6, "stage_seconds": 0.15})
    scheduler.run_once()
    time.sleep(0.25)  # 让任务跑过 1 个阶段

    with app.state.db.session() as session:
        job = session.get(Job, job_id)
        assert job.status == JobStatus.running.value
        job.cancel_requested = True

    scheduler._wait_in_flight()
    with app.state.db.session() as session:
        job = session.get(Job, job_id)
        assert job.status == JobStatus.cancelled.value


def test_lease_recovery_idempotent_requeues(app, scheduler):
    _, _, job_id = _submit(app, kind="mock_generation")
    with app.state.db.session() as session:
        job = session.get(Job, job_id)
        job.status = JobStatus.running.value
        job.owner = "dead-worker"
        job.lease_expires_at = utcnow() - timedelta(seconds=60)

    recovered = scheduler.recover_expired_leases()
    assert recovered == 1
    with app.state.db.session() as session:
        job = session.get(Job, job_id)
        assert job.status == JobStatus.queued.value
        assert job.owner is None


def test_lease_recovery_non_idempotent_needs_attention(app, scheduler):
    _, _, job_id = _submit(app, kind="test_remote_kind")
    with app.state.db.session() as session:
        job = session.get(Job, job_id)
        job.status = JobStatus.running.value
        job.owner = "dead-worker"
        job.lease_expires_at = utcnow() - timedelta(seconds=60)

    recovered = scheduler.recover_expired_leases()
    assert recovered == 1
    with app.state.db.session() as session:
        job = session.get(Job, job_id)
        # 有外部副作用的任务不得自动重跑，进入人工核实状态
        assert job.status == JobStatus.needs_attention.value
        assert "需人工核实" in (job.error or "")


def test_heartbeat_extends_lease(app, scheduler):
    _, _, job_id = _submit(app)
    with app.state.db.session() as session:
        job = session.get(Job, job_id)
        job.status = JobStatus.running.value
        job.owner = scheduler.worker_id
        job.lease_expires_at = utcnow() - timedelta(seconds=5)

    updated = scheduler.heartbeat_once()
    assert updated == 1
    with app.state.db.session() as session:
        job = session.get(Job, job_id)
        assert job.lease_expires_at > utcnow()


def test_max_concurrent_jobs_respected(app, settings, scheduler):
    # 并发上限 1：提交两个任务，一轮只领取一个
    settings.worker_max_concurrent_jobs = 1
    _submit(app, payload={"stages": 4, "stage_seconds": 0.2})
    _submit(app, payload={"stages": 4, "stage_seconds": 0.2})

    claimed = scheduler.run_once()
    assert claimed == 1
    scheduler._wait_in_flight()

    # 第一轮完成后，第二个任务可被领取
    claimed2 = scheduler.run_once()
    assert claimed2 == 1
    scheduler._wait_in_flight()
