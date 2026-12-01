"""Versioned financial statements and auditable metrics."""
from alembic import op
import sqlalchemy as sa
revision = '002'
down_revision = '001'

def upgrade():
    op.add_column('assets',sa.Column('identity_source',sa.Text))
    op.add_column('assets',sa.Column('verified_at',sa.DateTime(timezone=True)))
    op.create_table('financial_reports',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id'),nullable=False),
        sa.Column('period_end',sa.Date,nullable=False),sa.Column('type',sa.String(3),nullable=False),
        sa.Column('version',sa.Integer,nullable=False),sa.Column('scope',sa.String(15),nullable=False),
        sa.Column('source_url',sa.Text,nullable=False),sa.Column('content_hash',sa.String(64),nullable=False),
        sa.Column('disclosed_at',sa.DateTime(timezone=True)),sa.Column('ingested_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('company_id','period_end','type','version','scope','content_hash'))
    op.create_index('ix_financial_reports_company_id','financial_reports',['company_id'])
    op.create_table('financial_facts',
        sa.Column('id',sa.Integer,primary_key=True),sa.Column('report_id',sa.Integer,sa.ForeignKey('financial_reports.id'),nullable=False),
        sa.Column('statement',sa.String(15),nullable=False),sa.Column('account_code',sa.String(30),nullable=False),
        sa.Column('description',sa.Text,nullable=False),sa.Column('amount',sa.Numeric(30,8),nullable=False),
        sa.Column('period_start',sa.Date,nullable=False),sa.Column('period_end',sa.Date,nullable=False),
        sa.Column('period_type',sa.String(15),nullable=False),sa.Column('fiscal_order',sa.String(20),nullable=False),sa.Column('raw_json',sa.Text,nullable=False),
        sa.UniqueConstraint('report_id','statement','account_code','period_start','period_end','fiscal_order'))
    op.create_index('ix_financial_facts_report_id','financial_facts',['report_id'])
    op.create_table('financial_metrics',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id'),nullable=False),sa.Column('period_end',sa.Date,nullable=False),
        sa.Column('metric_code',sa.String(50),nullable=False),sa.Column('value',sa.Numeric(30,8)),sa.Column('calculation_version',sa.String(30),nullable=False),
        sa.Column('input_hash',sa.String(64),nullable=False),sa.Column('inputs_json',sa.Text,nullable=False),
        sa.Column('quality',sa.String(30),nullable=False),sa.Column('explanation',sa.Text,nullable=False),sa.Column('calculated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('company_id','period_end','metric_code','calculation_version','input_hash'))
    op.create_index('ix_financial_metrics_company_id','financial_metrics',['company_id'])

def downgrade():
    op.drop_column('assets','verified_at')
    op.drop_column('assets','identity_source')
    for table in ['financial_metrics','financial_facts','financial_reports']:
        op.drop_table(table)
