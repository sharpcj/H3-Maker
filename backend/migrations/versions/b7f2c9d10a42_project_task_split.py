"""项目/任务拆分：项目无状态，流水线挂到 Task。

- 新增 tasks 表（视频制作任务，参数对齐 MiniMax H3 视频生成 V2）
- workflow_runs/jobs/analysis/lyrics/storyboard/composition/renders：project_id → task_id
- projects：去掉 status，goal → description，新增 cover_asset_id
- 删除 project_inputs 表（字段并入 Task）
- 每个项目生成一个默认任务承接既有数据，并按产物推导任务状态

所有步骤带存在性检查，失败重跑可续。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "b7f2c9d10a42"
down_revision = "985c6b239033"
branch_labels = None
depends_on = None

# 需要从 project_id 改为 task_id 的表
REPOINT_TABLES = [
    "workflow_runs",
    "jobs",
    "analysis_revisions",
    "lyrics_revisions",
    "storyboard_revisions",
    "composition_revisions",
    "renders",
]


def _has_table(bind, name: str) -> bool:
    return bind.execute(
        sa.text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:n"), {"n": name}
    ).first() is not None


def _has_column(bind, table: str, column: str) -> bool:
    return any(r[1] == column for r in bind.execute(sa.text(f"PRAGMA table_info({table})")))


def _has_index(bind, name: str) -> bool:
    return bind.execute(
        sa.text("SELECT 1 FROM sqlite_master WHERE type='index' AND name=:n"), {"n": name}
    ).first() is not None


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S.%f")

    # 1. tasks 表
    if not _has_table(bind, "tasks"):
        op.create_table(
            "tasks",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("project_id", sa.String(32), sa.ForeignKey("projects.id"), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("reference_image_ids", sa.JSON(), nullable=False),
            sa.Column("reference_audio_asset_id", sa.String(32), sa.ForeignKey("assets.id"), nullable=True),
            sa.Column("reference_video_asset_ids", sa.JSON(), nullable=False),
            sa.Column("prompt", sa.Text(), nullable=False),
            sa.Column("model", sa.String(50), nullable=False),
            sa.Column("resolution", sa.String(10), nullable=False),
            sa.Column("aspect_ratio", sa.String(10), nullable=False),
            sa.Column("duration_seconds", sa.Integer(), nullable=False),
            sa.Column("iteration_steps", sa.Integer(), nullable=False),
            sa.Column("watermark", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
    if not _has_index(bind, "ix_tasks_project_id"):
        op.create_index("ix_tasks_project_id", "tasks", ["project_id"])
    if not _has_index(bind, "ix_tasks_status"):
        op.create_index("ix_tasks_status", "tasks", ["status"])

    # 2. 每个项目生成默认任务，吸收 project_inputs 最新版本的输入（已有任务的项目复用）
    projects = bind.execute(sa.text("SELECT id, name FROM projects ORDER BY created_at")).fetchall()
    task_of: dict[str, str] = {}
    for row in bind.execute(sa.text("SELECT id, project_id FROM tasks")).fetchall():
        task_of[row.project_id] = row.id

    latest_input: dict[str, sa.Row] = {}
    if _has_table(bind, "project_inputs"):
        for row in bind.execute(
            sa.text("SELECT * FROM project_inputs ORDER BY project_id, revision DESC")
        ).fetchall():
            latest_input.setdefault(row.project_id, row)

    for project in projects:
        if project.id in task_of:
            continue
        task_id = uuid.uuid4().hex
        task_of[project.id] = task_id
        pi = latest_input.get(project.id)
        ref_images = json.dumps([pi.character_image_id] if pi is not None and pi.character_image_id else [])
        ref_videos = "[]"
        prompt = ""
        audio = None
        if pi is not None:
            if pi.extra_asset_ids:
                ref_videos = pi.extra_asset_ids if isinstance(pi.extra_asset_ids, str) else json.dumps(pi.extra_asset_ids)
            prompt = pi.description or ""
            audio = pi.main_audio_asset_id
        bind.execute(
            sa.text(
                "INSERT INTO tasks (id, project_id, name, status, reference_image_ids, "
                "reference_audio_asset_id, reference_video_asset_ids, prompt, model, resolution, "
                "aspect_ratio, duration_seconds, iteration_steps, watermark, created_at, updated_at) "
                "VALUES (:id, :pid, :name, 'audio_analysis', :imgs, :audio, :vids, :prompt, "
                "'MiniMax-H3', '768P', '16:9', 10, 1, 0, :now, :now)"
            ),
            {
                "id": task_id, "pid": project.id, "name": project.name,
                "imgs": ref_images, "audio": audio, "vids": ref_videos, "prompt": prompt, "now": now,
            },
        )

    # 3. 流水线表加 task_id 并回填
    for table in REPOINT_TABLES:
        if not _has_column(bind, table, "task_id"):
            bind.execute(sa.text(f"ALTER TABLE {table} ADD COLUMN task_id VARCHAR(32)"))
        for project_id, task_id in task_of.items():
            bind.execute(
                sa.text(f"UPDATE {table} SET task_id = :tid WHERE project_id = :pid"),
                {"tid": task_id, "pid": project_id},
            )

    # 4. 删除旧 project_id 列、补 task_id 索引
    for table in REPOINT_TABLES:
        # 先删旧列上的索引，否则 batch 重建表时会尝试恢复它
        if _has_index(bind, f"ix_{table}_project_id"):
            op.drop_index(f"ix_{table}_project_id", table_name=table)
        if _has_column(bind, table, "project_id"):
            with op.batch_alter_table(table) as batch_op:
                batch_op.drop_column("project_id")
        if not _has_index(bind, f"ix_{table}_task_id"):
            op.create_index(f"ix_{table}_task_id", table, ["task_id"])

    # 5. projects：goal → description，去 status，加封面图
    if not _has_column(bind, "projects", "description"):
        bind.execute(sa.text("ALTER TABLE projects ADD COLUMN description TEXT NOT NULL DEFAULT ''"))
        bind.execute(sa.text("UPDATE projects SET description = goal"))
    if not _has_column(bind, "projects", "cover_asset_id"):
        bind.execute(sa.text("ALTER TABLE projects ADD COLUMN cover_asset_id VARCHAR(32) REFERENCES assets(id)"))
    with op.batch_alter_table("projects") as batch_op:
        if _has_column(bind, "projects", "goal"):
            batch_op.drop_column("goal")
        if _has_column(bind, "projects", "status"):
            batch_op.drop_column("status")

    # 6. project_inputs 并入 Task 后删除
    if _has_table(bind, "project_inputs"):
        op.drop_table("project_inputs")

    # 7. 按既有产物推导每个任务的流水线状态
    # 用原生 SQL 而非 Task ORM 模型：迁移须与模型后续新增列解耦
    from sqlalchemy.orm import Session

    from app import services

    with Session(bind) as session:
        task_ids = list(session.execute(sa.text("SELECT id FROM tasks")).scalars())
        for task_id in task_ids:
            stage, _detail = services.task_stage_detail(session, task_id)
            session.execute(
                sa.text("UPDATE tasks SET status = :status WHERE id = :id"),
                {"status": stage, "id": task_id},
            )
        session.flush()


def downgrade() -> None:
    bind = op.get_bind()

    # 流水线表恢复 project_id（经任务回指项目）
    for table in REPOINT_TABLES:
        if _has_index(bind, f"ix_{table}_task_id"):
            op.drop_index(f"ix_{table}_task_id", table_name=table)
        if not _has_column(bind, table, "project_id"):
            bind.execute(sa.text(f"ALTER TABLE {table} ADD COLUMN project_id VARCHAR(32)"))
        bind.execute(
            sa.text(
                f"UPDATE {table} SET project_id = (SELECT project_id FROM tasks WHERE tasks.id = {table}.task_id)"
            )
        )
        if _has_column(bind, table, "task_id"):
            with op.batch_alter_table(table) as batch_op:
                batch_op.drop_column("task_id")

    # projects 恢复 status / goal
    if not _has_column(bind, "projects", "status"):
        bind.execute(sa.text("ALTER TABLE projects ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'active'"))
    if not _has_column(bind, "projects", "goal"):
        bind.execute(sa.text("ALTER TABLE projects ADD COLUMN goal TEXT NOT NULL DEFAULT ''"))
        bind.execute(sa.text("UPDATE projects SET goal = description"))
    with op.batch_alter_table("projects") as batch_op:
        if _has_column(bind, "projects", "description"):
            batch_op.drop_column("description")
        if _has_column(bind, "projects", "cover_asset_id"):
            batch_op.drop_column("cover_asset_id")

    # project_inputs 恢复
    if not _has_table(bind, "project_inputs"):
        op.create_table(
            "project_inputs",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("project_id", sa.String(32), sa.ForeignKey("projects.id"), nullable=False),
            sa.Column("character_id", sa.String(32), nullable=True),
            sa.Column("character_image_id", sa.String(32), nullable=True),
            sa.Column("main_audio_asset_id", sa.String(32), nullable=True),
            sa.Column("extra_asset_ids", sa.JSON(), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        bind.execute(
            sa.text(
                "INSERT INTO project_inputs (id, project_id, character_id, character_image_id, "
                "main_audio_asset_id, extra_asset_ids, description, revision, created_at, updated_at) "
                "SELECT id, project_id, NULL, reference_image_ids, reference_audio_asset_id, "
                "reference_video_asset_ids, prompt, 1, created_at, updated_at FROM tasks"
            )
        )
    if _has_table(bind, "tasks"):
        op.drop_table("tasks")