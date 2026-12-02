import hashlib
import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.models import Company, FinancialMetric, HealthScore, ScoreDetail, ScoreRule, MarketObservation
from app.providers.cvm import canonical
from .rules import default_rules, select_model, validate_rules
from app.services.market import latest_observation

D=Decimal
# A partial score needs at least this share of the model's weight, and never
# without the criteria that define the sector (capital and credit for banks).
MIN_COVERAGE=D('0.70')
ESSENTIAL={'banking':{'capital_ratio','default_ratio'}}
SCORING_METHOD='cobertura-minima-70-v1'

def interpolate(value,points):
    points=[(D(str(x)),D(str(y))) for x,y in points]
    if value<=points[0][0]:return points[0][1]
    if value>=points[-1][0]:return points[-1][1]
    for (x0,y0),(x1,y1) in zip(points,points[1:]):
        if x0<=value<=x1:
            return y0+(value-x0)/(x1-x0)*(y1-y0)
    raise ValueError('Curva inválida')

def classify(score):
    if score is None:return 'Não avaliado'
    if score>=80:return 'Saudável'
    if score>=65:return 'Estável'
    if score>=45:return 'Atenção'
    return 'Risco elevado'

def ensure_defaults(db):
    for model in ['industrial','banking','utilities']:
        rules=default_rules(model)
        existing=db.scalar(select(ScoreRule).where(ScoreRule.sector_model==model,ScoreRule.model_version==rules['model_version']))
        if existing is None:
            db.add(ScoreRule(sector_model=model,model_version=rules['model_version'],rules_json=canonical(rules)))
    try:db.commit()
    except IntegrityError:
        db.rollback()
        seeded=set(db.scalars(select(ScoreRule.sector_model).where(ScoreRule.model_version=='preliminar-v1')))
        if seeded!={'industrial','banking','utilities'}:raise

def latest_metrics(db,company_id):
    result={}
    for metric in db.scalars(select(FinancialMetric).where(FinancialMetric.company_id==company_id).order_by(FinancialMetric.calculated_at.desc(),FinancialMetric.id.desc())):
        result.setdefault((metric.period_end,metric.metric_code),metric)
    return result

def critical_alerts(metrics,reference,model):
    alerts=[]
    def add(code,message,metric,severity='critical'):
        alerts.append({'code':code,'message':message,'severity':severity,'metric_id':metric.id,'reference_date':metric.period_end.isoformat(),'value':str(metric.value)})
    equity=metrics.get((reference,'equity'))
    if equity and equity.value is not None and equity.value<0:
        add('negative_equity','Patrimônio líquido consolidado negativo.',equity)
    periods=sorted({p for p,c in metrics if c=='operating_cashflow_ttm' and p<=reference},reverse=True)
    cash=[metrics[p,'operating_cashflow_ttm'] for p in periods[:3]]
    if model!='banking' and len(cash)==3 and all(m.value is not None and m.value<0 for m in cash):
        # Observations of overlapping TTM windows: do not describe as three independent years.
        add('recurring_negative_cash','Caixa operacional TTM negativo nas três últimas datas-base disponíveis (janelas sobrepostas).',cash[0])
    income=metrics.get((reference,'net_income_ttm'))
    if income and income.value is not None and income.value<0:
        add('negative_income','Prejuízo líquido consolidado em 12 meses.',income,'warning')
    if model=='banking':
        capital=metrics.get((reference,'capital_ratio'))
        if capital and capital.value is not None and capital.value<D('0.10'):
            add('low_capital_model','Índice de Basileia abaixo de 10%, faixa crítica preliminar do modelo. Não é verificação de limite regulatório individual.',capital)
        periods=sorted({p for p,c in metrics if c=='default_ratio' and p<=reference},reverse=True)
        if len(periods)>=2:
            current,prior=(metrics[p,'default_ratio'] for p in periods[:2])
            if current.value is not None and prior.value is not None and (current.value-prior.value>=D('0.015') or (prior.value>0 and current.value/prior.value>=D('1.5') and current.value-prior.value>=D('0.005'))):
                add('credit_deterioration','Deterioração relevante da inadimplência arrastada entre as duas últimas observações do BCB.',current)
    return alerts

def evaluate_company(db,company_id,today=None):
    today=today or date.today()
    company=db.get(Company,company_id)
    model=select_model(company)
    if model is None:
        return None
    ensure_defaults(db)
    rule=db.scalar(select(ScoreRule).where(ScoreRule.sector_model==model).order_by(ScoreRule.id.desc()).limit(1))
    rules=validate_rules(model,json.loads(rule.rules_json))
    metrics=latest_metrics(db,company_id)
    periods=sorted({p for p,c in metrics if c=='roe' and p<=today},reverse=True)
    if model=='banking':
        bank_periods={p for p,c in metrics if c=='capital_ratio' and p<=today}
        common=[p for p in periods if p in bank_periods]
        reference=common[0] if common else (periods[0] if periods else today)
    else:
        reference=periods[0] if periods else today
    market=latest_observation(db,company_id,today)
    values={code:m.value for (p,code),m in metrics.items() if p==reference and m.quality=='valid'}
    metric_ids={code:m.id for (p,code),m in metrics.items() if p==reference}
    market_fresh=market is not None and (today-market.price_date).days<=7
    parent_income=values.get('parent_income_ttm')
    values['price_earnings']=market.market_cap/parent_income if market_fresh and parent_income is not None and parent_income>0 else None
    ebitda,net_debt=values.get('ebitda_ttm'),values.get('net_debt')
    values['ev_ebitda']=(market.market_cap+net_debt)/ebitda if market_fresh and ebitda is not None and ebitda>0 and net_debt is not None else None
    stale=not periods or (today-reference).days>180
    missing=[];details=[]
    score=D(0);covered=D(0)
    for criterion in rules['criteria']:
        code=criterion['metric_code'];value=values.get(code)
        note=interpolate(value,criterion['points']).quantize(D('0.01'),rounding=ROUND_HALF_UP) if value is not None and not stale else None
        weight=D(str(criterion['weight']))
        if note is None:missing.append(code)
        else:score+=weight*note;covered+=weight
        explanation=criterion['label']+': '+('dados ausentes, desatualizados ou fórmula não aplicável; fica fora da nota' if note is None else f'valor {value}; interpolação da curva {criterion["points"]}, peso {criterion["weight"]}')
        details.append({'criterion_code':criterion['code'],'metric_code':code,'metric_value':value,'weight':weight,'score':note,'explanation':explanation})
    essential_missing=ESSENTIAL.get(model,set())&set(missing)
    if stale or covered<MIN_COVERAGE or essential_missing or not covered:score=None
    else:score=(score/covered).quantize(D('0.01'),rounding=ROUND_HALF_UP)
    alerts=critical_alerts(metrics,reference,model)
    market_provenance=json.loads(market.raw_json) if market else {}
    if market_provenance.get('quality')=='estimated':
        alerts.append({'code':'estimated_valuation','severity':'info','message':'Valuation usa composição de capital CVM de '+market_provenance['shares_reference_date']+' e fechamentos B3; eventos posteriores podem alterar a quantidade de ações.','reference_date':market.price_date.isoformat()})
    # Alerts from more recent CVM financials must not disappear when prudential data lag.
    latest=periods[0] if periods else reference
    if latest!=reference:
        known={a['code'] for a in alerts}
        alerts.extend(a for a in critical_alerts(metrics,latest,model) if a['code'] not in known)
    payload={'evaluation_date':today.isoformat(),'company_sector':company.sector,'company_industry':company.industry,'metric_ids':metric_ids,'values':{k:str(v) if v is not None else None for k,v in values.items()},'market_observation_id':market.id if market else None,'market_date':market.price_date.isoformat() if market else None,'market_cap':str(market.market_cap) if market else None,'market_source':market.source if market else None,'market_provenance':market_provenance,'ev_definition':'Capitalização + dívida financeira líquida; sem ajuste automático de arrendamentos/minoritários','alerts':alerts,'missing':missing,'stale':stale,'rules':rules,'coverage':str(covered),'scoring_method':SCORING_METHOD}
    encoded=canonical(payload)
    fingerprint=hashlib.sha256(encoded.encode()).hexdigest()
    existing=db.scalar(select(HealthScore).where(HealthScore.company_id==company_id,HealthScore.reference_date==reference,HealthScore.rule_id==rule.id,HealthScore.input_hash==fingerprint))
    if existing:return existing
    record=HealthScore(company_id=company_id,reference_date=reference,score=score,classification=classify(score),sector_model=model,model_version=rule.model_version,rule_id=rule.id,input_hash=fingerprint,inputs_json=encoded,alerts_json=canonical(alerts),missing_json=canonical(missing),stale=stale)
    db.add(record);db.flush()
    for detail in details:db.add(ScoreDetail(score_id=record.id,**detail))
    db.commit()
    return record
