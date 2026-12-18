"""角色分组与参考图支持拖拽排序：新增 sort_order 列并按创建时间回填。"""
from alembic import op
import sqlalchemy as sa

revision = 'f2a4c6e8b0d1'
down_revision = 'e9a2b3c4d5e6'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('character_image_groups', sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('character_images', sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'))
    # 按创建顺序回填组内序号（同一角色 + 同一分组内 0 起递增）
    op.execute("""
        UPDATE character_images SET sort_order = (
            SELECT COUNT(*) FROM character_images c2
            WHERE c2.character_id = character_images.character_id
              AND IFNULL(c2.group_id, '') = IFNULL(character_images.group_id, '')
              AND (c2.created_at, c2.rowid) < (character_images.created_at, character_images.rowid)
        )
    """)
    op.execute("""
        UPDATE character_image_groups SET sort_order = (
            SELECT COUNT(*) FROM character_image_groups g2
            WHERE g2.character_id = character_image_groups.character_id
              AND (g2.created_at, g2.rowid) < (character_image_groups.created_at, character_image_groups.rowid)
        )
    """)


def downgrade():
    op.drop_column('character_images', 'sort_order')
    op.drop_column('character_image_groups', 'sort_order')