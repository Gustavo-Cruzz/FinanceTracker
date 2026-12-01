from contextlib import contextmanager
from sqlalchemy import text

@contextmanager
def pipeline_lock(db):
    bind=db.get_bind()
    if bind.dialect.name!='postgresql':
        yield True
        return
    with bind.connect() as connection:
        acquired=connection.scalar(text('SELECT pg_try_advisory_lock(8340291)'))
        try:yield bool(acquired)
        finally:
            if acquired:connection.execute(text('SELECT pg_advisory_unlock(8340291)'))
