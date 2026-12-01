import hashlib
import json
from decimal import Decimal
from sqlalchemy import select
from app.models import Company,Asset,Position,PrudentialObservation,FinancialMetric
from app.providers.bcb import observations
from app.providers.cvm import canonical
from .scoring.rules import select_model

VERSION='bcb-ifdata-2025-v1'

def sync_prudential(db,client):
    companies=[c for c in db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()) if select_model(c)=='banking']
    if not companies:return 0
    added=0
    for data in observations(client,companies):
        existing=db.scalar(select(PrudentialObservation).where(PrudentialObservation.company_id==data['company_id'],PrudentialObservation.period_end==data['period_end'],PrudentialObservation.content_hash==data['content_hash']))
        if existing is None:
            existing=PrudentialObservation(**data);db.add(existing);db.flush();added+=1
        raw=json.loads(existing.raw_json)
        for code,value in raw['metrics'].items():
            payload={'prudential_observation_id':existing.id,'institution_code':existing.institution_code,'institution_name':existing.institution_name,'source':existing.source_url,'scope':existing.scope,'definition':raw['definition'] if code=='default_ratio' else 'Índice de Basileia informado pelo BCB; não é limite regulatório individual','cnpj_mapping':raw['mapping']}
            encoded=canonical(payload)
            fingerprint=hashlib.sha256(encoded.encode()).hexdigest()
            found=db.scalar(select(FinancialMetric.id).where(FinancialMetric.company_id==existing.company_id,FinancialMetric.period_end==existing.period_end,FinancialMetric.metric_code==code,FinancialMetric.calculation_version==VERSION,FinancialMetric.input_hash==fingerprint))
            if found:continue
            number=Decimal(value).quantize(Decimal('0.00000001')) if value is not None else None
            db.add(FinancialMetric(company_id=existing.company_id,period_end=existing.period_end,metric_code=code,value=number,calculation_version=VERSION,input_hash=fingerprint,inputs_json=encoded,quality='valid' if number is not None else 'insufficient',explanation=payload['definition']))
    db.commit()
    return added
