"""M0 冒烟测试（手动脚本）：建表 → 创建项目 → 提交模拟任务 → Worker 执行 → 验证产物。

用法：uv run python scripts/smoke.py
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.config import Settings  # noqa: E402
from app.db import Database  # noqa: E402
from app.domain import Base, Job, JobStatus, Project  # noqa: E402
from app import services  # noqa: E402
from app.jobs_registry import registered_kinds  # noqa: E402,F401
import app.mock_handler  # noqa: E402,F401
from app.scheduler import JobScheduler  # noqa: E402


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="h3maker-smoke-") as tmp:
        settings = Settings(data_dir=Path(tmp))
        db = Database(settings.db_path)
        Base.metadata.create_all(db.engine)

        with db.session() as session:
            project = services.create_project(session, "冒烟项目", "验证 M0 骨架")
            project_id = project.id

        with db.session() as session:
            project = session.get(Project, project_id)
            run, job = services.submit_run(
                session, project, "mock_generation", {"stages": 2, "stage_seconds": 0.1}
            )
            print(f"项目 {project_id} 运行 {run.id} 任务 {job.id} 已提交 (status={job.status})")

        scheduler = JobScheduler(db, settings)
        claimed = scheduler.run_once()
        print(f"调度一轮领取 {claimed} 个任务")
        scheduler._wait_in_flight()

        with db.session() as session:
            job = session.get(Job, job.id)
            print(f"任务最终状态: {job.status} attempt={job.attempt} error={job.error}")
            assert job.status == JobStatus.succeeded.value, "任务应成功"

        artifact_root = Path(tmp) / "projects" / project_id / "mock-output"
        artifacts = list(artifact_root.glob("*.json"))
        assert len(artifacts) == 1, f"应有 1 个产物文件，实际 {len(artifacts)}"
        print(f"产物: {artifacts[0]}")
        print("冒烟测试通过 ✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
