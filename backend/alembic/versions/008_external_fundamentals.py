"""Auditable observations from external fundamental data pages."""
from alembic import op
import sqlalchemy as sa
revision='008'
down_revision='007'

def upgrade():
    op.create_table('external_fundamental_snapshots',sa.Column('id',sa.Integer,primary_key=True),sa.Column('asset_id',sa.Integer,sa.ForeignKey('assets.id'),nullable=False),sa.Column('source_url',sa.Text,nullable=False),sa.Column('content_hash',sa.String(64),nullable=False),sa.Column('data_json',sa.Text,nullable=False),sa.Column('observed_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('asset_id','content_hash'))
    op.create_index('ix_external_fundamental_snapshots_asset_id','external_fundamental_snapshots',['asset_id'])

def downgrade():op.drop_table('external_fundamental_snapshots')
