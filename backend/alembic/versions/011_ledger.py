"""Trade ledger: imported/manual trades, corporate events and opening balances."""
from alembic import op
import sqlalchemy as sa
revision='011'
down_revision='010'

def upgrade():
    n=lambda:sa.Numeric(20,8)
    stamp=lambda name:sa.Column(name,sa.DateTime(timezone=True),nullable=False)
    op.create_table('trade_imports',sa.Column('id',sa.Integer,primary_key=True),sa.Column('source',sa.String(30),nullable=False),sa.Column('filename',sa.String(200),nullable=False),sa.Column('content_hash',sa.String(64),nullable=False),sa.Column('rows_added',sa.Integer,nullable=False),sa.Column('rows_duplicate',sa.Integer,nullable=False),sa.Column('ignored_json',sa.Text,nullable=False),stamp('imported_at'))
    op.create_table('trades',sa.Column('id',sa.Integer,primary_key=True),sa.Column('ticker',sa.String(12),nullable=False),sa.Column('trade_date',sa.Date,nullable=False),sa.Column('side',sa.String(4),nullable=False),sa.Column('quantity',n(),nullable=False),sa.Column('price',n(),nullable=False),sa.Column('fees',n(),nullable=False,server_default='0'),sa.Column('institution',sa.String(200)),sa.Column('source',sa.String(30),nullable=False),sa.Column('external_id',sa.String(64),nullable=False),sa.Column('import_id',sa.Integer,sa.ForeignKey('trade_imports.id')),sa.Column('raw_json',sa.Text),stamp('created_at'),sa.UniqueConstraint('external_id'),sa.CheckConstraint('quantity > 0'),sa.CheckConstraint('price >= 0'),sa.CheckConstraint('fees >= 0'),sa.CheckConstraint("side IN ('buy','sell')"))
    op.create_index('ix_trades_ticker','trades',['ticker'])
    op.create_table('ledger_events',sa.Column('id',sa.Integer,primary_key=True),sa.Column('ticker',sa.String(12),nullable=False),sa.Column('event_date',sa.Date,nullable=False),sa.Column('kind',sa.String(10),nullable=False),sa.Column('quantity',n()),sa.Column('unit_cost',n()),sa.Column('factor',n()),sa.Column('target_ticker',sa.String(12)),sa.Column('note',sa.String(300)),stamp('created_at'),sa.CheckConstraint("kind IN ('opening','split','bonus','rename')"))
    op.create_index('ix_ledger_events_ticker','ledger_events',['ticker'])
    op.add_column('portfolio_positions',sa.Column('ledger_managed',sa.Boolean,nullable=False,server_default=sa.false()))
    op.add_column('portfolio_positions',sa.Column('manual_quantity',n()))
    op.add_column('portfolio_positions',sa.Column('manual_average_price',n()))

def downgrade():
    for column in ['manual_average_price','manual_quantity','ledger_managed']:op.drop_column('portfolio_positions',column)
    for table in ['ledger_events','trades','trade_imports']:op.drop_table(table)
