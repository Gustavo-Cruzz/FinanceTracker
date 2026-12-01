"""Free closing data, share-capital provenance, snapshots and catch-up scheduling."""
from alembic import op
import sqlalchemy as sa
revision='005'
down_revision='004'

def upgrade():
    op.add_column('price_history',sa.Column('source_url',sa.Text))
    op.add_column('price_history',sa.Column('raw_json',sa.Text))
    op.add_column('companies',sa.Column('securities_json',sa.Text))
    op.add_column('sync_jobs',sa.Column('scheduled_date',sa.Date))
    if op.get_bind().dialect.name=='postgresql':
        op.execute("UPDATE sync_jobs SET scheduled_date=(started_at AT TIME ZONE 'America/Sao_Paulo')::date WHERE job_type LIKE 'daily_%'")
    op.create_table('share_capital',sa.Column('id',sa.Integer,primary_key=True),sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id'),nullable=False),sa.Column('period_end',sa.Date,nullable=False),sa.Column('type',sa.String(3),nullable=False),sa.Column('version',sa.Integer,nullable=False),*[sa.Column(name,sa.Numeric(30,0),nullable=False) for name in ['common_issued','preferred_issued','common_treasury','preferred_treasury']],sa.Column('source_url',sa.Text,nullable=False),sa.Column('content_hash',sa.String(64),nullable=False),sa.Column('raw_json',sa.Text,nullable=False),sa.Column('ingested_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('company_id','period_end','type','version','content_hash'))
    op.create_index('ix_share_capital_company_id','share_capital',['company_id'])
    op.create_table('portfolio_snapshots',sa.Column('id',sa.Integer,primary_key=True),sa.Column('snapshot_date',sa.Date,nullable=False,unique=True),sa.Column('captured_at',sa.DateTime(timezone=True),nullable=False),sa.Column('invested',sa.Numeric(50,16),nullable=False),sa.Column('market_value',sa.Numeric(50,16)),sa.Column('unrealized_gain',sa.Numeric(50,16)),sa.Column('complete',sa.Boolean,nullable=False),sa.Column('positions_json',sa.Text,nullable=False),sa.Column('content_hash',sa.String(64),nullable=False))

    op.create_table('backup_artifacts',sa.Column('id',sa.Integer,primary_key=True),sa.Column('backup_date',sa.Date,nullable=False,unique=True),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('filename',sa.String(120),nullable=False),sa.Column('sha256',sa.String(64),nullable=False),sa.Column('size_bytes',sa.Integer,nullable=False),sa.Column('uploaded',sa.Boolean,nullable=False),sa.Column('destination_host',sa.Text),sa.Column('manifest_json',sa.Text,nullable=False),sa.Column('restore_verified_at',sa.DateTime(timezone=True)))
    op.create_table('integrity_checks',sa.Column('id',sa.Integer,primary_key=True),sa.Column('check_date',sa.Date,nullable=False,unique=True),sa.Column('checked_at',sa.DateTime(timezone=True),nullable=False),sa.Column('status',sa.String(20),nullable=False),sa.Column('details_json',sa.Text,nullable=False))

def downgrade():
    op.drop_table('integrity_checks');op.drop_table('backup_artifacts')
    op.drop_table('portfolio_snapshots');op.drop_table('share_capital')
    op.drop_column('price_history','raw_json');op.drop_column('price_history','source_url')
    op.drop_column('sync_jobs','scheduled_date');op.drop_column('companies','securities_json')
