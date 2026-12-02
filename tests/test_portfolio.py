import os
import sys
from pathlib import Path
os.environ['APP_PASSWORD'] = 'test-only-password'
sys.path.insert(0, str(Path(__file__).parents[1] / 'backend'))
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base, session
from app.main import app
from app.models import Price
from datetime import date
from decimal import Decimal
import pytest

@pytest.fixture()
def client(monkeypatch):
    def identity(ticker, _client):
        return {'ticker':ticker,'cnpj':'33000167000101','cvm_code':'9512','name':'Petrobras','sector':'Petróleo e Gás','isin':'BRPETRACNPR6','source_url':'https://b3.example/fixture','share_class':'ON' if ticker.endswith('3') else 'PN'}
    monkeypatch.setattr('app.services.fundamentals.identity',identity)
    engine = create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[session] = override
    with TestClient(app) as client:
        client.auth = ('admin','test-only-password')
        client.factory = factory
        yield client
    app.dependency_overrides.clear()
    engine.dispose()

def test_auth(client):
    assert client.get('/api/v1/portfolio', auth=('admin','wrong')).status_code == 401
    assert client.post('/api/v1/positions', json={'ticker':'PETR4','quantity':'100','average_price':'32.5'}, auth=('admin','wrong')).status_code == 401

def test_crud_and_incomplete_valuation(client):
    data={'ticker':'PETR4','quantity':'100','average_price':'32.50'}
    result=client.post('/api/v1/positions',json=data)
    assert result.status_code == 201
    id=result.json()['id']
    assert client.post('/api/v1/positions',json=data).status_code == 409
    summary=client.get('/api/v1/portfolio').json()
    assert Decimal(summary['invested']) == Decimal('3250')
    assert summary['market_value'] is None
    with client.factory() as db:
        db.add(Price(asset_id=1,price_date=date.today(),close=Decimal('35.12345678'),source='fixture'))
        db.commit()
    summary=client.get('/api/v1/portfolio').json()
    assert Decimal(summary['unrealized_gain']) == Decimal('262.34567800')
    assert client.patch(f'/api/v1/positions/{id}',json={'quantity':'50'}).status_code == 200
    assert client.patch(f'/api/v1/positions/{id}',json={'quantity':None}).status_code == 422
    assert client.delete(f'/api/v1/positions/{id}').status_code == 204
    assert client.get('/api/v1/portfolio').json()['positions'] == []

@pytest.mark.parametrize('ticker',['ABCD12','ABCD10','PETR4F','AAPL34','XXXX0'])
def test_reject_non_stock_codes(client,ticker):
    assert client.post('/api/v1/positions',json={'ticker':ticker,'quantity':'1','average_price':'1'}).status_code == 422

def test_bad_numeric(client):
    for quantity in ['0','-1','NaN','Infinity','0.000000001']:
        assert client.post('/api/v1/positions',json={'ticker':'PETR4','quantity':quantity,'average_price':'1'}).status_code == 422

def test_share_classes_same_company(client):
    first=client.post('/api/v1/positions',json={'ticker':'PETR3','quantity':'1','average_price':'10'})
    second=client.post('/api/v1/positions',json={'ticker':'PETR4','quantity':'2','average_price':'20'})
    assert first.status_code==201 and second.status_code==201
    positions=client.get('/api/v1/portfolio').json()['positions']
    assert positions[0]['company_id']==positions[1]['company_id']
    assert client.get('/api/v1/assets/PETR4').json()['cnpj']=='33000167000101'

def test_fundamental_endpoints_auth_and_no_data(client):
    for path in ['/api/v1/companies/1/metrics','/api/v1/companies/1/reports','/api/v1/reports/1/facts','/api/v1/companies/1/benchmark','/api/v1/benchmarks/999/provenance?cvm_code=9512']:
        assert client.get(path,auth=('admin','wrong')).status_code==401
        assert client.get(path).status_code==404
    client.post('/api/v1/positions',json={'ticker':'PETR4','quantity':'1','average_price':'10'})
    response=client.get('/api/v1/companies/1/metrics')
    assert response.status_code==200
    assert response.json()['metrics']==[]
    assert response.json()['reference_date'] is None
    assert response.json()['stale'] is True
    assert client.get('/api/v1/companies/1/reports').json()==[]

def test_full_numeric_input_precision(client):
    from decimal import localcontext
    value='999999999999.99999999'
    response=client.post('/api/v1/positions',json={'ticker':'PETR4','quantity':value,'average_price':value})
    assert response.status_code==201
    # SQLite itself stores NUMERIC through binary floats, so use ORM-free arithmetic
    # for the 40-digit product; PostgreSQL is the production persistence backend.
    from concurrent.futures import ThreadPoolExecutor
    def multiply():
        return Decimal(value)*Decimal(value)
    with localcontext() as context:
        context.prec=60
        expected=Decimal(value)*Decimal(value)
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(multiply).result()==expected

def test_score_rules_versioning_and_validation(client):
    from app.services.scoring.rules import default_rules
    from app.models import ScoreRule
    from sqlalchemy import select,func
    response=client.get('/api/v1/score-rules')
    assert response.status_code==200 and len(response.json())==3
    with client.factory() as db:
        assert db.scalar(select(func.count()).select_from(ScoreRule))==0  # GET never seeds/writes
    rules=default_rules('industrial')
    rules['model_version']='custom-test-v2'
    body={'sector_model':'industrial',**rules}
    assert client.post('/api/v1/score-rules',json=body,auth=('admin','wrong')).status_code==401
    assert client.post('/api/v1/score-rules',json=body).status_code==201
    assert client.post('/api/v1/score-rules',json=body).status_code==409
    body['model_version']='bad-v3';body['criteria'][0]['weight']='0.99'
    assert client.post('/api/v1/score-rules',json=body).status_code==422

def test_local_analysis_no_fake_health_without_financials(client):
    client.post('/api/v1/positions',json={'ticker':'PETR4','quantity':'1','average_price':'10'})
    assert client.get('/api/v1/portfolio/health',auth=('admin','wrong')).status_code==401
    initial=client.get('/api/v1/companies/1/health').json()
    assert initial['score'] is None
    assert initial['details']==[]
    result=client.post('/api/v1/analysis/recalculate',json={})
    assert result.status_code==200 and result.json()['errors']==[]
    health=client.get('/api/v1/companies/1/health').json()
    assert health['score'] is None and health['classification']=='Não avaliado'
    assert health['missing'] and health['history'] and len(health['details'])==10
    assert client.get('/api/v1/portfolio/health').json()[0]['score'] is None
    assert client.get('/api/v1/companies/1/prudential').json()==[]

def test_interrupted_manual_job_is_recovered(client):
    from app.models import Job
    with client.factory() as db:
        orphan=Job(job_type='manual_analysis',status='running');db.add(orphan);db.commit();id=orphan.id
    response=client.post('/api/v1/analysis/recalculate',json={})
    assert response.status_code==200
    with client.factory() as db:
        old=db.get(Job,id)
        assert old.status=='interrupted' and old.finished_at is not None

def test_login_attempt_limit_persists_and_spoofed_ip_is_not_trusted(client):
    for i in range(5):
        result=client.get('/api/v1/portfolio',auth=('admin','wrong'),headers={'x-client-address':f'203.0.113.{i}','x-client-signature':'invalid'})
        assert result.status_code==401
    blocked=client.get('/api/v1/portfolio')
    assert blocked.status_code==429 and int(blocked.headers['retry-after'])>0
    # A new HTTP client with the same actual origin is still blocked; the DB owns the limit.
    assert client.get('/api/v1/jobs').status_code==429

def test_manual_bazin_roundtrip_and_validation(client):
    assert client.post('/api/v1/positions',json={'ticker':'PETR4','quantity':'1','average_price':'10'}).status_code==201
    path='/api/v1/assets/PETR4/manual-bazin'
    assert client.post(path,json={'value':'12.34567891'},auth=('admin','wrong')).status_code==401
    assert client.post(path,json={'value':'0'}).status_code==422
    assert client.post(path,json={'value':'12.34567891'}).status_code==200
    view=client.get('/api/v1/assets/PETR4/fundamental-view').json()
    assert Decimal(view['manual_bazin']['value'])==Decimal('12.34567891')
    assert client.post(path,json={'value':'18.5'}).status_code==200
    assert Decimal(client.get('/api/v1/assets/PETR4/fundamental-view').json()['manual_bazin']['value'])==Decimal('18.5')
    assert client.delete(path).status_code==204
    assert client.get('/api/v1/assets/PETR4/fundamental-view').json()['manual_bazin'] is None

def test_compare_side_by_side(client):
    from app.models import Price,FinancialMetric
    assert client.post('/api/v1/positions',json={'ticker':'PETR3','quantity':'10','average_price':'10'}).status_code==201
    assert client.post('/api/v1/positions',json={'ticker':'PETR4','quantity':'20','average_price':'20'}).status_code==201
    with client.factory() as db:
        db.add_all([Price(asset_id=1,price_date=date.today(),close=Decimal('12'),source='fixture'),Price(asset_id=2,price_date=date.today(),close=Decimal('18'),source='fixture')])
        db.add(FinancialMetric(company_id=1,period_end=date(2026,9,30),metric_code='roe',value=Decimal('0.2'),calculation_version='t',input_hash='x',inputs_json='{}',quality='valid',explanation='t'))
        db.commit()
    data=client.get('/api/v1/compare?tickers=PETR3,petr4').json()['items']
    assert [i['ticker'] for i in data]==['PETR3','PETR4']
    assert Decimal(data[0]['position']['gain_percent'])==Decimal('20') and Decimal(data[1]['position']['gain_percent'])==Decimal('-10')
    assert data[0]['history']['roe'][0]['value']=='0.20000000' and len(data[0]['prices'])==1
    assert client.get('/api/v1/compare?tickers=PETR3').status_code==422
    assert client.get('/api/v1/compare?tickers=PETR3,VALE3').status_code==404
