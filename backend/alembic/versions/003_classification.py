"""Keep full B3 classification without truncating official metadata."""
from alembic import op
import sqlalchemy as sa
revision='003'
down_revision='002'

def upgrade():
    with op.batch_alter_table('companies') as batch:
        batch.alter_column('sector',existing_type=sa.String(80),type_=sa.Text(),existing_nullable=False)
        batch.alter_column('industry',existing_type=sa.String(100),type_=sa.Text(),existing_nullable=True)

def downgrade():
    with op.batch_alter_table('companies') as batch:
        batch.alter_column('sector',existing_type=sa.Text(),type_=sa.String(80),existing_nullable=False)
        batch.alter_column('industry',existing_type=sa.Text(),type_=sa.String(100),existing_nullable=True)
