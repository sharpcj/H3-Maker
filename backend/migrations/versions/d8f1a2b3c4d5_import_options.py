"""保存多平台素材导入区间、模式和服务选择。"""
from alembic import op
import sqlalchemy as sa

revision = 'd8f1a2b3c4d5'
down_revision = 'b7f2c9d10a42'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('import_records', sa.Column('options', sa.JSON(), nullable=False, server_default='{}'))


def downgrade():
    op.drop_column('import_records', 'options')
