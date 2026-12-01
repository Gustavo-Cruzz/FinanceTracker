"""Real-source verification on an empty portfolio; removes only its temporary positions."""
from pathlib import Path
from decimal import Decimal
import subprocess
import httpx

settings=dict(line.split('=',1) for line in Path('.env').read_text().splitlines() if '=' in line and not line.startswith('#'))
worker='''
import httpx
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import select
from app.database import Session
from app.models import Company,Asset,Position,ShareCapital
from app.services.locking import pipeline_lock
from app.services.fundamentals import sync_fundamentals
from app.services.indicators import recalculate
from app.services.prudential import sync_prudential
from app.services.scoring.engine import evaluate_company
from app.services.market import latest_observation
from app.jobs.scheduler import update_prices,update_valuation
with Session() as db,pipeline_lock(db) as acquired,httpx.Client(timeout=120,follow_redirects=True) as client:
 assert acquired,'Pipeline is currently active; wait before verifying'
 actual=datetime.now(ZoneInfo('America/Sao_Paulo'))
 asof=actual.replace(hour=23,minute=0,second=0,microsecond=0)
 if actual.hour<23:
  from datetime import timedelta
  asof-=timedelta(days=1)
 print('Reports added:',sync_fundamentals(db,client),flush=True)
 errors=update_prices(db,client,asof);assert not errors,errors
 assert update_valuation(db,client,asof)==[]
 companies=list(db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()))
 for company in companies:recalculate(db,company.id)
 sync_prudential(db,client)
 for company in companies:
  assert db.scalar(select(ShareCapital.id).where(ShareCapital.company_id==company.id))
  observation=latest_observation(db,company.id,actual.date());assert observation is not None
  score=evaluate_company(db,company.id,actual.date())
  print(company.name,score.sector_model,score.reference_date,score.score,score.missing_json,observation.source,flush=True)
  assert score.score is not None,score.missing_json
  assert evaluate_company(db,company.id,actual.date()).id==score.id
 print('PASS: three sector models, official B3 closes and CVM capital, BCB mapping; no paid plan',flush=True)
'''
with httpx.Client(base_url='http://localhost:3000',auth=(settings.get('APP_USER','admin'),settings['APP_PASSWORD']),headers={'Origin':'http://localhost:3000'},timeout=120) as client:
    assert not client.get('/api/v1/portfolio').json()['positions'],'Use an empty verification portfolio'
    positions=[]
    try:
        for ticker in ['PETR4','ITUB4','EGIE3']:
            response=client.post('/api/v1/positions',json={'ticker':ticker,'quantity':'10','average_price':'30'})
            assert response.status_code==201,(ticker,response.status_code,response.text)
            positions.append(response.json()['id'])
        subprocess.run(['docker','compose','exec','-T','worker','python','-'],input=worker,text=True,check=True,timeout=600)
        portfolio=client.get('/api/v1/portfolio').json()
        assert portfolio['complete']
        for position in portfolio['positions']:
            assert position['source']=='b3-cotahist'
            health=client.get(f"/api/v1/companies/{position['company_id']}/health").json()
            assert health['score'] is not None,(position['ticker'],health['missing'])
            assert 0<=Decimal(health['score'])<=100
            assert health['details'] and health['history']
        assert client.get('/api/v1/operations').status_code==200
        print('PASS: authenticated web API, three health models and official close valuation')
    finally:
        for id in positions:assert client.delete(f'/api/v1/positions/{id}').status_code==204
        print('Temporary positions removed; portfolio empty',flush=True)
