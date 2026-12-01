import os
from decimal import DefaultContext, getcontext

# Products of two NUMERIC(20,8) values require up to 40 significant digits.
# Initialize current and future worker-thread contexts before calculations run.
DefaultContext.prec = 50
getcontext().prec = 50
from sqlalchemy import create_engine, URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker

class Base(DeclarativeBase):
    pass

database_url=os.environ.get('DATABASE_URL')
if not database_url and os.environ.get('DB_PASSWORD'):
    database_url=URL.create('postgresql+psycopg',username=os.environ.get('DB_USER','carteira'),password=os.environ['DB_PASSWORD'],host=os.environ.get('DB_HOST','db'),port=int(os.environ.get('DB_PORT','5432')),database=os.environ.get('DB_NAME','carteira'))
engine = create_engine(database_url or 'sqlite:///./carteira.db', pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)

def session():
    with Session() as db:
        yield db
