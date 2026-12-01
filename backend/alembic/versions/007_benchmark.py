"""Sector-wide, source-audited financial comparisons."""
from alembic import op
import sqlalchemy as sa
revision='007'
down_revision='006'

def upgrade():
    op.create_table('sector_benchmarks',sa.Column('id',sa.Integer,primary_key=True),sa.Column('company_id',sa.Integer,sa.ForeignKey('companies.id'),nullable=False),sa.Column('reference_date',sa.Date,nullable=False),sa.Column('sector',sa.Text,nullable=False),sa.Column('calculation_version',sa.String(40),nullable=False),sa.Column('input_hash',sa.String(64),nullable=False),sa.Column('summary_json',sa.Text,nullable=False),sa.Column('provenance_json',sa.Text,nullable=False),sa.Column('calculated_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('company_id','reference_date','calculation_version','input_hash'))
    op.create_index('ix_sector_benchmarks_company_id','sector_benchmarks',['company_id'])

def downgrade():op.drop_table('sector_benchmarks')
