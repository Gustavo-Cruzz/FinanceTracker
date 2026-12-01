import hashlib
from datetime import date,datetime
from decimal import Decimal
from sqlalchemy import select
from app.models import PortfolioSnapshot
from app.providers.cvm import canonical
from .portfolio import summary

def capture_snapshot(db,day):
    existing=db.scalar(select(PortfolioSnapshot).where(PortfolioSnapshot.snapshot_date==day))
    if existing:return existing
    data=summary(db,day)
    # Snapshot is a capture of currently registered quantities, not retroactive trade reconstruction.
    positions=[]
    for row in data['positions']:
        positions.append({key:(str(value) if isinstance(value,Decimal) else value.isoformat() if isinstance(value,(date,datetime)) else value) for key,value in row.items()})
    encoded=canonical(positions)
    record=PortfolioSnapshot(snapshot_date=day,invested=data['invested'],market_value=data['market_value'],unrealized_gain=data['unrealized_gain'],complete=data['complete'],positions_json=encoded,content_hash=hashlib.sha256(encoded.encode()).hexdigest())
    db.add(record);db.commit()
    return record
