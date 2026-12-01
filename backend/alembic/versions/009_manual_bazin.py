"""User-entered Bazin target by asset."""
from alembic import op
import sqlalchemy as sa
revision='009'
down_revision='008'

def upgrade():
    op.create_table('manual_bazin',sa.Column('asset_id',sa.Integer,sa.ForeignKey('assets.id'),primary_key=True),sa.Column('value',sa.Numeric(20,8),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.CheckConstraint('value > 0'))

def downgrade():op.drop_table('manual_bazin')
