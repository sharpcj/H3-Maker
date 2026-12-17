"""24 FPS 分镜时间轴与本地驱动音频。"""
from alembic import op
import sqlalchemy as sa

revision = 'e9a2b3c4d5e6'
down_revision = 'd8f1a2b3c4d5'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('shots') as batch:
        batch.add_column(sa.Column('start_frame', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('end_frame', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('generation_duration_seconds', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('drive_audio_asset_id', sa.String(32), nullable=True))
        batch.add_column(sa.Column('audio_preparation', sa.JSON(), nullable=False, server_default='{}'))
        batch.create_foreign_key('fk_shots_drive_audio', 'assets', ['drive_audio_asset_id'], ['id'])


def downgrade():
    with op.batch_alter_table('shots') as batch:
        batch.drop_constraint('fk_shots_drive_audio', type_='foreignkey')
        for name in ('audio_preparation','drive_audio_asset_id','generation_duration_seconds','end_frame','start_frame'):
            batch.drop_column(name)
