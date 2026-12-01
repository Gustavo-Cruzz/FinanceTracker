"""Initial portfolio schema."""
from alembic import op
import sqlalchemy as sa
revision = '001'
down_revision = None

def upgrade():
    op.create_table('companies', sa.Column('id', sa.Integer, primary_key=True), sa.Column('name', sa.String(200), nullable=False), sa.Column('cnpj', sa.String(18), unique=True), sa.Column('cvm_code', sa.String(10), unique=True), sa.Column('sector', sa.String(80), nullable=False), sa.Column('industry', sa.String(100)))
    op.create_table('assets', sa.Column('id', sa.Integer, primary_key=True), sa.Column('company_id', sa.Integer, sa.ForeignKey('companies.id'), nullable=False), sa.Column('ticker', sa.String(10), unique=True, nullable=False), sa.Column('share_class', sa.String(10), nullable=False), sa.Column('isin', sa.String(12)), sa.Column('active', sa.Boolean, nullable=False))
    op.create_table('portfolio_positions', sa.Column('id', sa.Integer, primary_key=True), sa.Column('asset_id', sa.Integer, sa.ForeignKey('assets.id'), unique=True, nullable=False), sa.Column('quantity', sa.Numeric(20,8), nullable=False), sa.Column('average_price', sa.Numeric(20,8), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False), sa.CheckConstraint('quantity > 0'), sa.CheckConstraint('average_price >= 0'))
    op.create_table('price_history', sa.Column('id', sa.Integer, primary_key=True), sa.Column('asset_id', sa.Integer, sa.ForeignKey('assets.id'), nullable=False), sa.Column('price_date', sa.Date, nullable=False), sa.Column('close', sa.Numeric(20,8), nullable=False), sa.Column('adjusted_close', sa.Numeric(20,8)), sa.Column('source', sa.String(40), nullable=False), sa.Column('ingested_at', sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint('asset_id','price_date','source'), sa.CheckConstraint('close > 0'))
    op.create_table('sync_jobs', sa.Column('id', sa.Integer, primary_key=True), sa.Column('job_type', sa.String(40), nullable=False), sa.Column('started_at', sa.DateTime(timezone=True), nullable=False), sa.Column('finished_at', sa.DateTime(timezone=True)), sa.Column('status', sa.String(20), nullable=False), sa.Column('error_message', sa.Text))

def downgrade():
    for table in ['sync_jobs','price_history','portfolio_positions','assets','companies']:
        op.drop_table(table)
