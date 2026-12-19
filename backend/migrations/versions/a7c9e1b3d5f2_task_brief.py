"""任务拆分创作要求与提示词：tasks 新增 brief 列。"""
from alembic import op
import sqlalchemy as sa

revision = 'a7c9e1b3d5f2'
down_revision = 'f2a4c6e8b0d1'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('tasks', sa.Column('brief', sa.Text(), nullable=False, server_default=''))


def downgrade():
    op.drop_column('tasks', 'brief')