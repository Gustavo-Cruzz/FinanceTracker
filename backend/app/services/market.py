import hashlib
from sqlalchemy import select
from app.models import MarketObservation

def save_observation(db,company_id,result):
    cap=getattr(result,'market_cap',None)
    if cap is None:
        return
    content=result.raw_json
    fingerprint=hashlib.sha256(content.encode()).hexdigest()
    exists=db.scalar(select(MarketObservation.id).where(MarketObservation.company_id==company_id,MarketObservation.price_date==result.price_date,MarketObservation.source=='brapi-v2',MarketObservation.content_hash==fingerprint))
    if not exists:
        db.add(MarketObservation(company_id=company_id,price_date=result.price_date,market_cap=cap,source='brapi-v2',content_hash=fingerprint,raw_json=content))

def latest_observation(db,company_id,today):
    from sqlalchemy import case
    return db.scalar(select(MarketObservation).where(MarketObservation.company_id==company_id,MarketObservation.price_date<=today,MarketObservation.source!='cvm-capital+b3-close').order_by(MarketObservation.price_date.desc(),case((MarketObservation.source=='brapi-v2',1),else_=0).desc(),MarketObservation.ingested_at.desc(),MarketObservation.id.desc()).limit(1))

def estimate_from_capital(db,company,closes,today):
    """Disabled until the share-unit scale is independently verified per filing.

    CVM permits units or thousands, and the composition CSV omits this scale.
    Historical observations remain available for audit but are not selected.
    """
    return None
