import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'backend'))
from datetime import date,timedelta
from decimal import Decimal
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
import pytest
from app.database import Base
from app.models import Company,FinancialMetric,MarketObservation,ScoreRule,HealthScore,ScoreDetail
from app.services.scoring.engine import evaluate_company,classify,interpolate,ensure_defaults
from app.services.scoring.rules import default_rules,validate_rules,select_model
from app.services.indicators import recalculate
from app.services.fundamentals import ingest_archive

@pytest.fixture
def db():
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine,expire_on_commit=False) as db:yield db
    engine.dispose()

@pytest.mark.parametrize('value,label',[(None,'Não avaliado'),('0','Risco elevado'),('44.99','Risco elevado'),('45','Atenção'),('64.99','Atenção'),('65','Estável'),('79.99','Estável'),('80','Saudável'),('100','Saudável')])
def test_classification(value,label):
    assert classify(Decimal(value) if value is not None else None)==label

@pytest.mark.parametrize('model',['industrial','banking','utilities'])
def test_rules_weights_and_interpolation(model):
    rules=default_rules(model)
    assert validate_rules(model,rules)==rules
    assert sum(Decimal(c['weight']) for c in rules['criteria'])==1
    assert interpolate(Decimal('5'),[['0','0'],['10','100']])==50
    assert interpolate(Decimal('-20'),[['0','0'],['10','100']])==0
    assert interpolate(Decimal('20'),[['0','0'],['10','100']])==100
    rules['criteria'][0]['weight']='0.999999'
    with pytest.raises(ValueError):validate_rules(model,rules)

def add_metric(db,company_id,code,value,end):
    record=FinancialMetric(company_id=company_id,period_end=end,metric_code=code,value=Decimal(value) if value is not None else None,calculation_version='fixture-v1',input_hash=code+str(end),inputs_json='{}',quality='valid' if value is not None else 'insufficient',explanation='Controlled test fixture')
    db.add(record)

def bank(db,today,default='0.02'):
    company=Company(name='Banco de teste',sector='Financeiro',industry='Financeiro / Intermediários Financeiros / Bancos')
    db.add(company);db.flush()
    for code,value in {'roe':'0.30','capital_ratio':'0.20','default_ratio':default,'income_growth':'0.30','parent_income_ttm':'100','equity':'500'}.items():add_metric(db,company.id,code,value,today)
    db.add(MarketObservation(company_id=company.id,price_date=today,market_cap=Decimal('500'),source='fixture',content_hash='a'*64,raw_json='{}'))
    db.commit();return company

def test_high_score_does_not_suppress_critical_credit_alert(db):
    today=date(2026,9,30)
    company=bank(db,today)
    add_metric(db,company.id,'default_ratio','0.001',date(2026,6,30));db.commit()
    result=evaluate_company(db,company.id,today)
    assert result.score==Decimal('96.25')
    assert result.classification=='Saudável'
    assert 'credit_deterioration' in {a['code'] for a in json.loads(result.alerts_json)}
    assert evaluate_company(db,company.id,today).id==result.id
    assert db.scalar(select(func.count()).select_from(HealthScore))==1
    assert db.scalar(select(func.count()).select_from(ScoreDetail))==5

def test_missing_or_old_data_never_redistributes_weights(db):
    today=date(2026,9,30)
    company=bank(db,today)
    capital=db.scalar(select(FinancialMetric).where(FinancialMetric.metric_code=='capital_ratio'))
    capital.value=None;capital.quality='insufficient';db.commit()
    result=evaluate_company(db,company.id,today)
    assert result.score is None and result.classification=='Não avaliado'
    assert 'capital_ratio' in json.loads(result.missing_json)
    old=evaluate_company(db,company.id,today+timedelta(days=181))
    assert old.score is None and old.stale
    assert old.id!=result.id

def test_rule_versions_are_preserved(db):
    today=date(2026,9,30);company=bank(db,today)
    original=evaluate_company(db,company.id,today)
    rules=default_rules('banking');rules['model_version']='custom-v2'
    rules['criteria'][0]['points']=[['0','0'],['1','10']]
    db.add(ScoreRule(sector_model='banking',model_version='custom-v2',rules_json=json.dumps(rules)));db.commit()
    changed=evaluate_company(db,company.id,today)
    assert changed.rule_id!=original.rule_id and changed.score<original.score
    assert db.get(HealthScore,original.id).score==Decimal('96.25')

def test_real_three_sector_metrics_and_missing_taxonomy(db):
    fixtures=Path(__file__).parent/'fixtures'/'cvm'
    companies={}
    for code,name,sector in [('9512','Petrobras','Petróleo e Gás'),('19348','Itaú','Financeiro / Bancos'),('17329','Engie','Utilidade Pública / Energia Elétrica')]:
        company=Company(name=name,sector=sector,cvm_code=code);db.add(company);db.flush();companies[code]=company
    for kind,year in [('ITR',2023),('DFP',2023),('ITR',2024),('DFP',2024),('ITR',2025)]:ingest_archive(db,fixtures/f'{kind.lower()}_cia_aberta_{year}.zip',kind,year,companies)
    for company in companies.values():recalculate(db,company.id)
    end=date(2025,9,30)
    def value(code,metric):return db.scalar(select(FinancialMetric.value).where(FinancialMetric.company_id==companies[code].id,FinancialMetric.metric_code==metric,FinancialMetric.period_end==end).order_by(FinancialMetric.id.desc()).limit(1))
    assert value('9512','ebitda_ttm')>0
    assert value('9512','interest_coverage')>0
    assert value('9512','fcf_ttm')>0
    assert value('9512','roic') is not None
    assert value('17329','ebitda_ttm')>0
    assert value('17329','roic') is not None
    assert value('19348','roe')>0
    assert value('19348','parent_income_ttm')>0
    assert value('19348','current_liabilities') is None  # deposits/financial liabilities are not generic current liabilities
    assert value('19348','operating_profit_ttm') is None  # bank 3.05 is pretax, not industrial EBIT
    for company in companies.values():
        db.add(MarketObservation(company_id=company.id,price_date=end,market_cap=Decimal('400000000000'),source='test-valuation-only',content_hash=str(company.id)*64,raw_json='{}'))
    db.commit()
    industrial=evaluate_company(db,companies['9512'].id,end)
    utility=evaluate_company(db,companies['17329'].id,end)
    assert industrial.score is not None,industrial.missing_json
    assert utility.score is not None,utility.missing_json
    bank_score=evaluate_company(db,companies['19348'].id,end)
    assert bank_score.score is None and 'capital_ratio' in bank_score.missing_json
    assert select_model(companies['19348'])=='banking'

def test_invalid_curves_and_bank_credit_cannot_be_removed():
    rules=default_rules('banking')
    rules['criteria']=[{'code':'roe','metric_code':'roe','label':'ROE','dimension':'Rentabilidade','weight':'1','points':[['0','0'],['1','100']]}]
    with pytest.raises(ValueError,match='capital e crédito'):validate_rules('banking',rules)
    rules=default_rules('industrial')
    rules['criteria'][0]['points']=[['0','0'],['0','100']]
    with pytest.raises(ValueError):validate_rules('industrial',rules)
    rules['criteria'][0]['points']=[['NaN','0'],['1','100']]
    with pytest.raises(ValueError):validate_rules('industrial',rules)
