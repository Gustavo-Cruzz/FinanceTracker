import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'backend'))
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
import json
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
import pytest
from app.database import Base
from app.models import Company, FinancialReport, FinancialFact, FinancialMetric, Job
from app.providers.cvm import parse_archive
from app.services.fundamentals import ingest_archive
from app.services.indicators import Inputs, recalculate
from app.jobs.scheduler import run_stage

FIXTURES=Path(__file__).parent/'fixtures'/'cvm'

@pytest.fixture
def db():
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine,expire_on_commit=False) as db:
        company=Company(name='Petrobras',cnpj='33000167000101',cvm_code='9512',sector='Petróleo e Gás')
        db.add(company);db.commit()
        yield db
    engine.dispose()

def load(db):
    company=db.scalar(select(Company))
    added=0
    for kind,year in [('DFP',2023),('ITR',2024),('DFP',2024),('ITR',2025)]:
        added+=ingest_archive(db,FIXTURES/f'{kind.lower()}_cia_aberta_{year}.zip',kind,year,{'9512':company})
    return added

def metric(db,code,end):
    return db.scalar(select(FinancialMetric).where(FinancialMetric.metric_code==code,FinancialMetric.period_end==end).order_by(FinancialMetric.id.desc()).limit(1))

def test_real_cvm_ingestion_idempotent_and_raw(db):
    assert load(db)>0
    reports=db.scalar(select(func.count()).select_from(FinancialReport))
    facts=db.scalar(select(func.count()).select_from(FinancialFact))
    assert load(db)==0
    assert db.scalar(select(func.count()).select_from(FinancialReport))==reports
    assert db.scalar(select(func.count()).select_from(FinancialFact))==facts
    for fact in db.scalars(select(FinancialFact)):
        raw=json.loads(fact.raw_json)
        assert fact.amount==Decimal(raw['VL_CONTA'])*(1000 if raw['ESCALA_MOEDA']=='MIL' else 1)
    report=db.scalar(select(FinancialReport).where(FinancialReport.type=='ITR',FinancialReport.period_end==date(2025,3,31)))
    assert report.disclosed_at.date()==date(2025,5,12)
    assert report.source_url.startswith('https://dados.cvm.gov.br/')
    assert len(report.content_hash)==64

def test_ttm_and_quarter_real_statements(db):
    load(db)
    source=Inputs(db,1)
    end=date(2025,9,30)
    # Assert independent published account totals, not a sum of accumulated quarters.
    assert recalculate(db,1)>0
    assert recalculate(db,1)==0
    annual=source.ytd('revenue',date(2024,12,31))
    prior=source.ytd('revenue',date(2024,9,30))
    current=source.ytd('revenue',end)
    assert metric(db,'revenue_ttm',end).value==Decimal('491446000000')
    assert metric(db,'revenue_ttm',end).value==current+annual-prior
    assert metric(db,'revenue_quarter',end).value==Decimal('127906000000')
    assert metric(db,'revenue_quarter',end).value==current-source.ytd('revenue',date(2025,6,30))
    assert metric(db,'revenue_ttm',end).value != sum(source.ytd('revenue',d) for d in [date(2025,3,31),date(2025,6,30),end])
    assert json.loads(metric(db,'revenue_ttm',end).inputs_json)['fact_ids']
    assert metric(db,'revenue_ttm',end).quality=='valid'
    # Two classes / parent-company individual statements must not inflate consolidated revenue.
    assert metric(db,'revenue_ttm',date(2023,3,31)) is None

def test_missing_inputs_are_null(db):
    company=db.scalar(select(Company))
    ingest_archive(db,FIXTURES/'itr_cia_aberta_2025.zip','ITR',2025,{'9512':company})
    recalculate(db,company.id)
    result=metric(db,'revenue_ttm',date(2025,9,30))
    assert result.value is None
    assert result.quality=='insufficient'
    assert metric(db,'revenue_quarter',date(2025,9,30)).value is not None

def test_new_version_preserves_old_and_recomputes(db):
    load(db)
    recalculate(db,1)
    end=date(2025,9,30)
    old=metric(db,'revenue_quarter',end)
    report=db.scalar(select(FinancialReport).where(FinancialReport.company_id==1,FinancialReport.period_end==end,FinancialReport.scope=='con'))
    revised=FinancialReport(company_id=1,period_end=end,type=report.type,version=report.version+1,scope='con',source_url=report.source_url,content_hash='f'*64,disclosed_at=datetime.now(timezone.utc))
    db.add(revised);db.flush()
    for fact in list(db.scalars(select(FinancialFact).where(FinancialFact.report_id==report.id))):
        data={column.name:getattr(fact,column.name) for column in FinancialFact.__table__.columns if column.name not in {'id','report_id'}}
        if fact.statement=='DRE' and fact.account_code=='3.01' and fact.period_start==date(2025,1,1) and fact.period_end==end:
            data['amount']+=Decimal('1000')
            raw=json.loads(data['raw_json']);raw['VL_CONTA']=str(Decimal(raw['VL_CONTA'])+1);raw['VERSAO']=str(revised.version);data['raw_json']=json.dumps(raw)
        db.add(FinancialFact(report_id=revised.id,**data))
    db.commit()
    recalculate(db,1)
    new=metric(db,'revenue_quarter',end)
    assert new.id != old.id
    assert new.value==old.value+1000
    assert db.get(FinancialMetric,old.id).value==old.value
    assert db.get(FinancialReport,report.id).version<revised.version

def test_daily_stage_and_interrupted_recovery(db):
    today=datetime.now(timezone.utc).replace(hour=21)
    calls=[]
    def task(db,client,current): calls.append(current);return []
    assert run_stage(db,None,today,'test_stage',task)
    assert not run_stage(db,None,today,'test_stage',task)
    assert len(calls)==1
    job=db.scalar(select(Job))
    job.status='running';db.commit()
    assert run_stage(db,None,today,'test_stage',task)
    assert len(calls)==2
    assert db.get(Job,job.id).status=='interrupted'

def test_same_version_changed_content_is_preserved(db,tmp_path):
    import zipfile,io,csv
    load(db)
    recalculate(db,1)
    old=metric(db,'revenue_quarter',date(2025,9,30))
    updated=tmp_path/'changed.zip'
    with zipfile.ZipFile(FIXTURES/'itr_cia_aberta_2025.zip') as source,zipfile.ZipFile(updated,'w') as target:
        for info in source.infolist():
            data=source.read(info)
            if info.filename=='itr_cia_aberta_DRE_con_2025.csv':
                reader=csv.DictReader(io.StringIO(data.decode('latin1')),delimiter=';')
                output=io.StringIO();writer=csv.DictWriter(output,reader.fieldnames,delimiter=';');writer.writeheader()
                for row in reader:
                    if row['DT_REFER']=='2025-09-30' and row['CD_CONTA']=='3.01' and row['DT_INI_EXERC']=='2025-01-01' and row['DT_FIM_EXERC']=='2025-09-30':
                        row['VL_CONTA']=str(Decimal(row['VL_CONTA'])+1)
                    writer.writerow(row)
                data=output.getvalue().encode('latin1')
            target.writestr(info.filename,data)
    company=db.scalar(select(Company))
    assert ingest_archive(db,updated,'ITR',2025,{'9512':company})==1
    assert ingest_archive(db,updated,'ITR',2025,{'9512':company})==0
    recalculate(db,1)
    assert metric(db,'revenue_quarter',date(2025,9,30)).value==old.value+1000
    versions=list(db.scalars(select(FinancialReport).where(FinancialReport.period_end==date(2025,9,30),FinancialReport.scope=='con')))
    assert len(versions)==2
    assert versions[0].version==versions[1].version
    assert versions[0].content_hash!=versions[1].content_hash

def test_price_update_idempotent_and_weekends(db,monkeypatch):
    from app.models import Asset,Position,Price,now
    from app.jobs.scheduler import update_prices
    asset=Asset(company_id=1,ticker='PETR4',share_class='PN',isin='BRPETRACNPR6',verified_at=now())
    db.add(asset);db.flush();db.add(Position(asset_id=asset.id,quantity=Decimal('10'),average_price=Decimal('30')));db.commit()
    db.get(Company,1).securities_json='[{"ticker":"PETR4","isin":"BRPETRACNPR6"}]';db.commit()
    calls=[]
    def official(client,asof,expected):
        calls.append(expected)
        return {'PETR4':{'ticker':'PETR4','isin':'BRPETRACNPR6','price_date':date(2025,9,29),'close':Decimal('35.25'),'source_url':'https://b3.example/fixture','raw_line':'official test fixture'}}
    monkeypatch.setattr('app.jobs.scheduler.official_closes',official)
    monkeypatch.delenv('BRAPI_TOKEN',raising=False)
    monday=datetime(2025,9,29,21,tzinfo=timezone.utc)
    assert update_prices(db,None,monday)==[]
    assert update_prices(db,None,monday)==[]
    assert db.scalar(select(func.count()).select_from(Price))==1
    saturday=datetime(2025,10,4,21,tzinfo=timezone.utc)
    assert update_prices(db,None,saturday)==[]
    assert len(calls)==2
