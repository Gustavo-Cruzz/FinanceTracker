"""Daily pipeline, serialized by PostgreSQL; interrupted stages resume idempotently."""
import argparse
import logging
import os
import time
import json
from datetime import timedelta
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import httpx
from sqlalchemy import select, text
from app.database import Session, engine
from app.models import Asset, Company, Position, Price, Job, now
from app.services.fundamentals import register_asset, sync_fundamentals
from app.services.indicators import recalculate
from app.services.market import save_observation,estimate_from_capital
from app.providers.cotahist import latest as official_closes
from app.services.snapshots import capture_snapshot
from app.services.backup import run_backup
from app.services.ledger import register_pending
from app.services.integrity import check_integrity
from app.services.benchmark import sync_benchmarks
from app.services.prudential import sync_prudential
from app.services.scoring.engine import evaluate_company

logging.basicConfig(level=logging.INFO)

def safe_error(exc):
    # Never store request headers/URLs or credentials from external library exceptions.
    return str(exc)[:1000] if isinstance(exc, ValueError) else type(exc).__name__

def update_prices(db,client,current):
    errors=[]
    if current.weekday()>4:return errors
    assets=list(db.scalars(select(Asset).join(Position,Position.asset_id==Asset.id)))
    if not assets:return errors
    expected={}
    valid=[]
    for asset in assets:
        try:
            company=db.get(Company,asset.company_id)
            if not asset.verified_at or not company.securities_json:
                asset=register_asset(db,asset.ticker,client);db.commit()
                company=db.get(Company,asset.company_id)
            expected.update({item['ticker']:item['isin'] for item in json.loads(company.securities_json)})
            valid.append(asset)
        except Exception as exc:
            db.rollback();errors.append(f'{asset.ticker}: {safe_error(exc)}')
    if not valid:return errors
    closes=official_closes(client,current.date(),expected)
    for asset in valid:
        ticker=asset.ticker
        try:
            close=closes.get(ticker)
            if close is None:
                errors.append(f'{ticker}: sem negociação no arquivo de fechamento mais recente da B3');continue
            existing=db.scalar(select(Price).where(Price.asset_id==asset.id,Price.price_date==close['price_date'],Price.source=='b3-cotahist'))
            if not existing:db.add(Price(asset_id=asset.id,price_date=close['price_date'],close=close['close'],source='b3-cotahist',source_url=close['source_url'],raw_json=json.dumps({'raw_line':close['raw_line'],'quotation_factor':close.get('quotation_factor',1)})))
            db.commit()
            # Delayed brapi quotes and market cap are collected by the budget-aware market tick.
        except Exception as exc:
            db.rollback();errors.append(f'{ticker}: {safe_error(exc)}')
    return errors

def update_external_fundamentals(db,client,current):
    from app.providers.verificaacoes import sync_asset,SourceError
    errors=[]
    for asset in db.scalars(select(Asset).join(Position,Position.asset_id==Asset.id)):
        try:sync_asset(db,client,asset)
        except Exception as exc:
            db.rollback();errors.append(f'{asset.ticker}: {safe_error(exc)}')
    return errors

def update_snapshots(db,client,current):
    capture_snapshot(db,current.date())
    return []

def update_valuation(db,client,current):
    companies=list(db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()))
    expected={item['ticker']:item['isin'] for company in companies for item in json.loads(company.securities_json or '[]')}
    if not expected:return []
    closes=official_closes(client,current.date(),expected)
    for company in companies:estimate_from_capital(db,company,closes,current.date())
    db.commit()
    return []

def update_fundamentals(db,client,current):
    sync_fundamentals(db,client,current.year)
    return []

def update_indicators(db,client,current):
    errors=[]
    companies=list(db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()))
    for company in companies:
        try:
            recalculate(db,company.id)
        except Exception as exc:
            db.rollback()
            errors.append(f'Empresa {company.id}: {safe_error(exc)}')
    return errors

def update_prudential(db,client,current):
    sync_prudential(db,client)
    return []

def update_scores(db,client,current):
    errors=[]
    companies=list(db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()))
    for company in companies:
        try:evaluate_company(db,company.id,current.date())
        except Exception as exc:
            db.rollback();errors.append(f'Empresa {company.id}: {safe_error(exc)}')
    return errors

def update_benchmarks(db,client,current):
    sync_benchmarks(db,client,current.date())
    return []

def update_integrity(db,client,current):
    record=check_integrity(db,current.date())
    return json.loads(record.details_json)['issues']

def update_backup(db,client,current):
    run_backup(db,current.date())
    return []

STAGES=[('daily_prices',update_prices),('daily_verificaacoes',update_external_fundamentals),('daily_snapshot',update_snapshots),('daily_fundamentals',update_fundamentals),('daily_valuation',update_valuation),('daily_indicators',update_indicators),('daily_prudential',update_prudential),('daily_scores',update_scores),('daily_sector_benchmark',update_benchmarks),('daily_integrity',update_integrity),('daily_backup',update_backup)]

def in_zone(value,zone):
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(zone)

def run_stage(db,client,current,name,task):
    previous=db.scalar(select(Job).where(Job.job_type==name).order_by(Job.id.desc()).limit(1))
    if previous:
        if previous.status=='running':
            # Owning the global lock proves no other compliant worker is executing this stage.
            previous.status='interrupted'
            previous.finished_at=now()
            previous.error_message='Processo anterior interrompido; etapa retomada com operações idempotentes.'
            db.commit()
        elif (previous.scheduled_date or in_zone(previous.started_at,current.tzinfo).date())==current.date():
            return False
    job=Job(job_type=name,scheduled_date=current.date())
    db.add(job)
    db.commit()
    job_id=job.id
    try:
        errors=task(db,client,current)
        status='partial' if errors else 'success'
    except Exception as exc:
        db.rollback()
        errors=[safe_error(exc)]
        status='error'
    job=db.get(Job,job_id)
    job.status=status
    job.error_message='\n'.join(errors) or None
    job.finished_at=now()
    db.commit()
    return True

def run_initial_sync(db, client, current):
    """Process queued position registrations under the same lock as the daily pipeline."""
    jobs=list(db.scalars(select(Job).where(Job.job_type=='initial_sync',Job.status.in_(['queued','running'])).order_by(Job.id)))
    if not jobs:return False
    ids=[job.id for job in jobs]
    for job in jobs:job.status='running'
    db.commit()
    # Before the configured close, and on weekends, use the most recent completed session.
    while current.weekday()>4:current-=timedelta(days=1)
    errors=[]
    for name,task in STAGES:
        if name in {'daily_snapshot','daily_integrity','daily_backup'}:continue
        try:
            errors.extend(f'{name}: {error}' for error in task(db,client,current))
        except Exception as exc:
            db.rollback();errors.append(f'{name}: {safe_error(exc)}')
    for job in db.scalars(select(Job).where(Job.id.in_(ids))):
        job.status='partial' if errors else 'success'
        job.error_message='\n'.join(errors) or None
        job.finished_at=now()
    db.commit()
    return True

def run_daily():
    zone=ZoneInfo(os.environ.get('APP_TIMEZONE','America/Sao_Paulo'))
    actual=datetime.now(zone)
    hour=int(os.environ.get('APP_SYNC_HOUR','23'))
    if not 0<=hour<=23:raise ValueError('APP_SYNC_HOUR deve estar entre 0 e 23')
    current=actual.replace(hour=hour,minute=0,second=0,microsecond=0)
    if actual<current:current-=timedelta(days=1)
    with engine.connect() as lock:
        if not lock.scalar(text('SELECT pg_try_advisory_lock(8340291)')):
            return
        try:
            with Session() as db, httpx.Client(timeout=120,follow_redirects=True) as client:
                # First: it may create positions and queue their initial sync.
                register_pending(db,client)
                run_initial_sync(db,client,current)
                for name,task in STAGES:
                    run_stage(db,client,current,name,task)
        finally:
            lock.execute(text('SELECT pg_advisory_unlock(8340291)'))

def run_market_tick():
    """Quotes, history, dividends and ticker catalog within the brapi monthly budget."""
    from app.services.market_data import tick
    with engine.connect() as lock:
        postgres=engine.dialect.name=='postgresql'
        if postgres and not lock.scalar(text('SELECT pg_try_advisory_lock(8340292)')):
            return
        try:
            with Session() as db, httpx.Client(timeout=30,follow_redirects=True) as client:
                for error in tick(db,client):
                    logging.warning('Dados de mercado: %s',error)
        finally:
            if postgres:lock.execute(text('SELECT pg_advisory_unlock(8340292)'))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--once',action='store_true',help='Verificar uma vez o horário e as etapas pendentes, sem contornar o limite diário')
    options=parser.parse_args()
    while True:
        try:
            run_daily()
        except Exception:
            logging.exception('Falha no agendador')
        try:
            run_market_tick()
        except Exception:
            logging.exception('Falha na atualização de mercado')
        if options.once:
            break
        time.sleep(60)
