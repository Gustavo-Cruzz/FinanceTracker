from decimal import Decimal
from sqlalchemy import select,func,text
from app.models import Position,Price,FinancialReport,FinancialFact,FinancialMetric,ScoreRule,IntegrityCheck,Trade
from app.providers.cvm import canonical
from .scoring.rules import validate_rules

def check_integrity(db,day):
    existing=db.scalar(select(IntegrityCheck).where(IntegrityCheck.check_date==day))
    if existing:return existing
    issues=[]
    for p in db.scalars(select(Position)):
        if not p.quantity.is_finite() or p.quantity<=0 or not p.average_price.is_finite() or p.average_price<0:issues.append(f'Posição {p.id} inválida')
        price=db.scalar(select(Price).where(Price.asset_id==p.asset_id,Price.price_date<=day).order_by(Price.price_date.desc()).limit(1))
        if not price:issues.append(f'Posição {p.id} ainda sem cotação')
        elif (day-price.price_date).days>4:issues.append(f'Posição {p.id}: cotação de {price.price_date}, possivelmente atrasada')
    for table,field in [(Price,'close'),(FinancialFact,'amount'),(FinancialMetric,'value')]:
        for id,value in db.execute(select(table.id,getattr(table,field))):
            if value is not None and not value.is_finite():issues.append(f'{table.__tablename__} {id}: valor não finito')
    for rule in db.scalars(select(ScoreRule)):
        import json
        try:validate_rules(rule.sector_model,json.loads(rule.rules_json))
        except (ValueError,TypeError,ArithmeticError):issues.append(f'Regra {rule.id} inválida')
    if db.get_bind().dialect.name=='postgresql':
        invalid=db.scalars(text("SELECT conname FROM pg_constraint WHERE contype='f' AND NOT convalidated"))
        issues.extend('Chave estrangeira não validada: '+name for name in invalid)
    counts={model.__tablename__:db.scalar(select(func.count()).select_from(model)) for model in [Position,Trade,Price,FinancialReport,FinancialFact,FinancialMetric]}
    record=IntegrityCheck(check_date=day,status='warning' if issues else 'ok',details_json=canonical({'checks':'Valores financeiros finitos, restrições de posições, presença de preços e regras; integridade referencial protegida por FKs do banco. Não é verificação física offline de páginas PostgreSQL.','counts':counts,'issues':issues}))
    db.add(record);db.commit()
    return record
