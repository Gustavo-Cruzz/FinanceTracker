"""Delayed quotes, dividends, provider quota accounting and ticker catalog (brapi)."""
from alembic import op
import sqlalchemy as sa
revision='010'
down_revision='009'

def upgrade():
    n=lambda p,s:sa.Numeric(p,s)
    op.create_table('asset_quotes',sa.Column('asset_id',sa.Integer,sa.ForeignKey('assets.id'),primary_key=True),sa.Column('price',n(20,8),nullable=False),sa.Column('change',n(20,8)),sa.Column('change_percent',n(20,8)),sa.Column('previous_close',n(20,8)),sa.Column('day_high',n(20,8)),sa.Column('day_low',n(20,8)),sa.Column('week52_high',n(20,8)),sa.Column('week52_low',n(20,8)),sa.Column('volume',n(30,0)),sa.Column('market_cap',n(30,8)),sa.Column('quote_time',sa.DateTime(timezone=True),nullable=False),sa.Column('short_name',sa.Text),sa.Column('logo_url',sa.Text),sa.Column('source',sa.String(40),nullable=False),sa.Column('fetched_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('dividends',sa.Column('id',sa.Integer,primary_key=True),sa.Column('asset_id',sa.Integer,sa.ForeignKey('assets.id'),nullable=False),sa.Column('label',sa.String(40),nullable=False),sa.Column('rate',n(20,10),nullable=False),sa.Column('ex_date',sa.Date),sa.Column('payment_date',sa.Date),sa.Column('approved_on',sa.Date),sa.Column('related_to',sa.Text),sa.Column('source',sa.String(40),nullable=False),sa.Column('fetched_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('asset_id','label','ex_date','payment_date','rate'))
    op.create_index('ix_dividends_asset_id','dividends',['asset_id'])
    op.create_table('provider_usage',sa.Column('id',sa.Integer,primary_key=True),sa.Column('provider',sa.String(30),nullable=False),sa.Column('period',sa.String(7),nullable=False),sa.Column('requests',sa.Integer,nullable=False,server_default='0'),sa.Column('remaining_reported',sa.Integer),sa.Column('last_status',sa.Integer),sa.Column('last_error',sa.Text),sa.Column('blocked_features_json',sa.Text,nullable=False,server_default='[]'),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('provider','period'))
    op.create_table('ticker_catalog',sa.Column('symbol',sa.String(12),primary_key=True),sa.Column('name',sa.Text,nullable=False),sa.Column('sub_type',sa.String(20)),sa.Column('sector',sa.Text),sa.Column('logo_url',sa.Text),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))

def downgrade():
    for table in ['ticker_catalog','provider_usage','dividends','asset_quotes']:op.drop_table(table)
