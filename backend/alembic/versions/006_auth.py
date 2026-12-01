"""Persistent authentication attempt limits."""
from alembic import op
import sqlalchemy as sa
revision='006'
down_revision='005'

def upgrade():
    op.create_table('auth_throttle',sa.Column('client_key',sa.String(64),primary_key=True),sa.Column('failures',sa.Integer,nullable=False),sa.Column('window_started_at',sa.DateTime(timezone=True),nullable=False))

def downgrade():op.drop_table('auth_throttle')
