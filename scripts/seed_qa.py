"""Populate only the isolated carteira-qa stack with public financial data."""
from pathlib import Path
import subprocess
import httpx

settings=dict(line.split('=',1) for line in Path('.qa.env').read_text().splitlines() if '=' in line)
compose=['docker','compose','--env-file','.qa.env','-p','carteira-qa']
worker='''
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import select
import httpx
from app.database import Session
from app.models import Company,Asset,Position,SectorBenchmark,FinancialMetric
from app.services.locking import pipeline_lock
from app.services.fundamentals import sync_fundamentals
from app.services.indicators import recalculate
from app.services.prudential import sync_prudential
from app.services.scoring.engine import evaluate_company
from app.services.benchmark import sync_benchmarks
from app.services.snapshots import capture_snapshot
from app.jobs.scheduler import update_prices,update_valuation
with Session() as db,pipeline_lock(db) as acquired,httpx.Client(timeout=120,follow_redirects=True) as client:
 assert acquired
 actual=datetime.now(ZoneInfo('America/Sao_Paulo'));due=actual.replace(hour=23,minute=0,second=0,microsecond=0)
 if actual<due:
  from datetime import timedelta
  due-=timedelta(days=1)
 print('QA: ingesting public statements',flush=True)
 sync_fundamentals(db,client)
 errors=update_prices(db,client,due);assert not errors,errors
 update_valuation(db,client,due)
 companies=list(db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()))
 for company in companies:recalculate(db,company.id)
 sync_prudential(db,client)
 for company in companies:
  result=evaluate_company(db,company.id);print('QA health',company.cvm_code,result.score,flush=True)
 print('QA: computing same-date sector cohorts',flush=True)
 print('QA benchmarks added:',sync_benchmarks(db,client),flush=True)
 for benchmark in db.scalars(select(SectorBenchmark)):
  import json
  summary=json.loads(benchmark.summary_json)
  print('QA cohort',benchmark.sector,[(m['metric_code'],m['sample_count'],m['eligible_peers']) for m in summary['metrics']],flush=True)
 capture_snapshot(db,actual.date())
'''
with httpx.Client(base_url='http://localhost:3400',auth=(settings['APP_USER'],settings['APP_PASSWORD']),headers={'Origin':'http://localhost:3400'},timeout=120) as client:
    existing=client.get('/api/v1/portfolio').json()['positions']
    for ticker,quantity,average in [('PETR4','100','32.50'),('ITUB4','50','35'),('EGIE3','80','25')]:
        if ticker not in {p['ticker'] for p in existing}:
            response=client.post('/api/v1/positions',json={'ticker':ticker,'quantity':quantity,'average_price':average})
            assert response.status_code==201,(response.status_code,response.text)
    subprocess.run([*compose,'exec','-T','worker','python','-'],input=worker,text=True,check=True,timeout=600)
    for position in client.get('/api/v1/portfolio').json()['positions']:
        benchmark=client.get(f"/api/v1/companies/{position['company_id']}/benchmark").json()
        assert benchmark['available'] and benchmark['metrics']
        assert any(m['sample_count']>=3 for m in benchmark['metrics']),benchmark
        assert client.get(f"/api/v1/companies/{position['company_id']}/health").json()['score'] is not None
print('PASS: isolated QA portfolio and sector-wide public-data cohorts ready')
