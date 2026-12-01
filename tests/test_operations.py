import sys,os,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'backend'))
from datetime import date,datetime,timezone
from decimal import Decimal
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
import httpx
import pytest
from cryptography.fernet import InvalidToken
from app.database import Base
from app.models import Company,Asset,Position,Price,BackupArtifact,ShareCapital,MarketObservation
from app.services.backup import run_backup,cipher,upload,BackupError
from app.services.snapshots import capture_snapshot
from app.services.market import estimate_from_capital,latest_observation

@pytest.fixture
def db():
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine,expire_on_commit=False) as db:yield db
    engine.dispose()

def test_encrypted_backup_is_idempotent_and_key_separate(db,tmp_path,monkeypatch):
    monkeypatch.setenv('BACKUP_DIR',str(tmp_path/'backups'));monkeypatch.setenv('BACKUP_KEY_FILE',str(tmp_path/'keys'/'backup.key'))
    monkeypatch.delenv('BACKUP_KEY',raising=False);monkeypatch.delenv('BACKUP_UPLOAD_URL_TEMPLATE',raising=False)
    plaintext=b'PGDMP'+b'financial-data-private-1234567890'
    monkeypatch.setattr('app.services.backup.create_dump',lambda engine:(plaintext,{'alembic_version':'005','tables':{}}))
    first=run_backup(db,date(2026,11,30))
    path=tmp_path/'backups'/first.filename
    assert path.read_bytes()!=plaintext and plaintext not in path.read_bytes()
    assert cipher().decrypt(path.read_bytes())==plaintext
    assert (tmp_path/'keys'/'backup.key').stat().st_mode & 0o777==0o600
    assert run_backup(db,date(2026,11,30)).id==first.id
    assert db.scalar(select(func.count()).select_from(BackupArtifact))==1
    token=bytearray(path.read_bytes());token[-10]^=1
    with pytest.raises(InvalidToken):cipher().decrypt(bytes(token))
    path.write_bytes(bytes(token))
    with pytest.raises(BackupError,match='hash'):run_backup(db,date(2026,11,30))

def test_only_ciphertext_is_uploaded_over_https(tmp_path,monkeypatch,caplog):
    path=tmp_path/'carteira.dump.fernet';path.write_bytes(b'ciphertext-only')
    monkeypatch.setenv('BACKUP_UPLOAD_URL_TEMPLATE','https://backup.example/{filename}?signature=private-test-signature')
    monkeypatch.setenv('BACKUP_UPLOAD_AUTHORIZATION','Bearer private-test-authorization')
    requests=[]
    def handler(request):requests.append(request);return httpx.Response(201)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert upload(path,client)==(True,'backup.example')
    assert requests[0].content==b'ciphertext-only'
    assert requests[0].headers['authorization']=='Bearer private-test-authorization'
    assert 'private-test-signature' not in caplog.text and 'private-test-authorization' not in caplog.text
    monkeypatch.setenv('BACKUP_UPLOAD_URL_TEMPLATE','http://backup.example/{filename}')
    with pytest.raises(BackupError,match='HTTPS'):upload(path)

def test_snapshots_preserve_registered_quantities_and_missing_prices(db):
    company=Company(name='Example',sector='Indústria');db.add(company);db.flush()
    asset=Asset(company_id=company.id,ticker='TEST3',share_class='ON');db.add(asset);db.flush()
    position=Position(asset_id=asset.id,quantity=Decimal('10'),average_price=Decimal('25'));db.add(position);db.commit()
    first=capture_snapshot(db,date(2026,11,30))
    assert first.invested==250 and first.market_value is None and not first.complete
    position.quantity=20;db.commit()
    assert capture_snapshot(db,date(2026,11,30)).id==first.id
    assert Decimal(json.loads(first.positions_json)[0]['quantity'])==10
    db.add(Price(asset_id=asset.id,price_date=date(2026,12,1),close=Decimal('30'),source='fixture'));db.commit()
    # A past scheduled snapshot must not use a future quote.
    second=capture_snapshot(db,date(2026,11,29))
    assert second.market_value is None
    third=capture_snapshot(db,date(2026,12,1))
    assert third.market_value==600 and third.unrealized_gain==100 and third.complete

def test_unverified_cvm_share_scale_is_not_used_for_market_cap(db):
    from app.models import MarketObservation
    company=Company(name='Example',sector='Indústria');db.add(company);db.flush()
    db.add(MarketObservation(company_id=company.id,price_date=date(2026,11,30),market_cap=Decimal('100'),source='cvm-capital+b3-close',content_hash='a',raw_json='{}'));db.commit()
    assert latest_observation(db,company.id,date(2026,11,30)) is None
    estimate_from_capital(db,company,{},date(2026,11,30))
    assert db.scalar(select(func.count()).select_from(MarketObservation))==1

def test_initial_sync_processes_queued_jobs_even_after_daily_run(db,monkeypatch):
    from zoneinfo import ZoneInfo
    from app.models import Job
    from app.jobs import scheduler
    db.add_all([Job(job_type='daily_prices',status='success',scheduled_date=date(2026,11,30)),Job(job_type='initial_sync',status='queued')]);db.commit()
    called=[]
    def collect(db,client,current):
        called.append(current.date())
        return []
    monkeypatch.setattr(scheduler,'STAGES',[('daily_prices',collect)])
    saturday=datetime(2026,12,5,23,tzinfo=ZoneInfo('America/Sao_Paulo'))
    assert scheduler.run_initial_sync(db,None,saturday)
    assert called==[date(2026,12,4)]
    assert db.scalar(select(Job).where(Job.job_type=='initial_sync')).status=='success'
    assert not scheduler.run_initial_sync(db,None,saturday)
