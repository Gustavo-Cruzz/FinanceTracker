"""Auditable sector models, evaluation history and market/prudential provenance."""
from alembic import op
import sqlalchemy as sa
revision='004'
down_revision='003'

def upgrade():
    op.create_table('market_observations',sa.Column('id',sa.Integer,primary_key=True),sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id'),nullable=False),sa.Column('price_date',sa.Date,nullable=False),sa.Column('market_cap',sa.Numeric(30,8),nullable=False),sa.Column('source',sa.String(40),nullable=False),sa.Column('content_hash',sa.String(64),nullable=False),sa.Column('raw_json',sa.Text,nullable=False),sa.Column('ingested_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('company_id','price_date','source','content_hash'))
    op.create_index('ix_market_observations_company_id','market_observations',['company_id'])
    op.create_table('prudential_observations',sa.Column('id',sa.Integer,primary_key=True),sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id'),nullable=False),sa.Column('period_end',sa.Date,nullable=False),sa.Column('institution_code',sa.String(30),nullable=False),sa.Column('institution_name',sa.Text,nullable=False),sa.Column('scope',sa.String(50),nullable=False),sa.Column('source_url',sa.Text,nullable=False),sa.Column('content_hash',sa.String(64),nullable=False),sa.Column('raw_json',sa.Text,nullable=False),sa.Column('ingested_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('company_id','period_end','content_hash'))
    op.create_index('ix_prudential_observations_company_id','prudential_observations',['company_id'])
    op.create_table('score_rules',sa.Column('id',sa.Integer,primary_key=True),sa.Column('sector_model',sa.String(30),nullable=False),sa.Column('model_version',sa.String(40),nullable=False),sa.Column('rules_json',sa.Text,nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('sector_model','model_version'))
    op.create_table('health_scores',sa.Column('id',sa.Integer,primary_key=True),sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id'),nullable=False),sa.Column('reference_date',sa.Date,nullable=False),sa.Column('evaluated_at',sa.DateTime(timezone=True),nullable=False),sa.Column('score',sa.Numeric(5,2)),sa.Column('classification',sa.String(30),nullable=False),sa.Column('sector_model',sa.String(30),nullable=False),sa.Column('model_version',sa.String(40),nullable=False),sa.Column('rule_id',sa.Integer,sa.ForeignKey('score_rules.id'),nullable=False),sa.Column('input_hash',sa.String(64),nullable=False),sa.Column('inputs_json',sa.Text,nullable=False),sa.Column('alerts_json',sa.Text,nullable=False),sa.Column('missing_json',sa.Text,nullable=False),sa.Column('stale',sa.Boolean,nullable=False),sa.UniqueConstraint('company_id','reference_date','rule_id','input_hash'),sa.CheckConstraint('score IS NULL OR (score >= 0 AND score <= 100)'))
    op.create_index('ix_health_scores_company_id','health_scores',['company_id'])
    op.create_table('score_details',sa.Column('id',sa.Integer,primary_key=True),sa.Column('score_id',sa.Integer,sa.ForeignKey('health_scores.id'),nullable=False),sa.Column('criterion_code',sa.String(50),nullable=False),sa.Column('metric_code',sa.String(50),nullable=False),sa.Column('metric_value',sa.Numeric(30,8)),sa.Column('weight',sa.Numeric(8,6),nullable=False),sa.Column('score',sa.Numeric(5,2)),sa.Column('explanation',sa.Text,nullable=False),sa.UniqueConstraint('score_id','criterion_code'))
    op.create_index('ix_score_details_score_id','score_details',['score_id'])

def downgrade():
    for table in ['score_details','health_scores','score_rules','prudential_observations','market_observations']:
        op.drop_table(table)
