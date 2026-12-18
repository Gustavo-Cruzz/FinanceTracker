from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint, CheckConstraint, Text, false
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base

def now():
    return datetime.now(timezone.utc)

class Company(Base):
    __tablename__ = 'companies'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    cnpj: Mapped[str | None] = mapped_column(String(18), unique=True)
    cvm_code: Mapped[str | None] = mapped_column(String(10), unique=True)
    sector: Mapped[str] = mapped_column(Text, default='Não classificado')
    industry: Mapped[str | None] = mapped_column(Text)
    securities_json: Mapped[str | None] = mapped_column(Text)

class Asset(Base):
    __tablename__ = 'assets'
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey('companies.id'))
    ticker: Mapped[str] = mapped_column(String(10), unique=True)
    share_class: Mapped[str] = mapped_column(String(10))
    isin: Mapped[str | None] = mapped_column(String(12))
    active: Mapped[bool] = mapped_column(default=True)
    identity_source: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class Position(Base):
    __tablename__ = 'portfolio_positions'
    __table_args__ = (CheckConstraint('quantity > 0'), CheckConstraint('average_price >= 0'))
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey('assets.id'), unique=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    average_price: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    # When true, quantity and average price come from the trade ledger; manual_* keep what the user had typed.
    ledger_managed: Mapped[bool] = mapped_column(default=False, server_default=false())
    manual_quantity: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    manual_average_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

class Price(Base):
    __tablename__ = 'price_history'
    __table_args__ = (UniqueConstraint('asset_id', 'price_date', 'source'), CheckConstraint('close > 0'))
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey('assets.id'))
    price_date: Mapped[date] = mapped_column(Date)
    close: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    adjusted_close: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    source_url: Mapped[str | None] = mapped_column(Text)
    raw_json: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(40))
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Job(Base):
    __tablename__ = 'sync_jobs'
    id: Mapped[int] = mapped_column(primary_key=True)
    job_type: Mapped[str] = mapped_column(String(40))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default='running')
    error_message: Mapped[str | None] = mapped_column(Text)
    scheduled_date: Mapped[date | None] = mapped_column(Date)

class FinancialReport(Base):
    __tablename__ = 'financial_reports'
    __table_args__ = (UniqueConstraint('company_id', 'period_end', 'type', 'version', 'scope', 'content_hash'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey('companies.id'), index=True)
    period_end: Mapped[date] = mapped_column(Date)
    type: Mapped[str] = mapped_column(String(3))
    version: Mapped[int]
    scope: Mapped[str] = mapped_column(String(15))
    source_url: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    disclosed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class FinancialFact(Base):
    __tablename__ = 'financial_facts'
    __table_args__ = (UniqueConstraint('report_id', 'statement', 'account_code', 'period_start', 'period_end', 'fiscal_order'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey('financial_reports.id'), index=True)
    statement: Mapped[str] = mapped_column(String(15))
    account_code: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(Text)
    amount: Mapped[Decimal] = mapped_column(Numeric(30, 8))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    period_type: Mapped[str] = mapped_column(String(15))
    fiscal_order: Mapped[str] = mapped_column(String(20))
    raw_json: Mapped[str] = mapped_column(Text)

class FinancialMetric(Base):
    __tablename__ = 'financial_metrics'
    __table_args__ = (UniqueConstraint('company_id', 'period_end', 'metric_code', 'calculation_version', 'input_hash'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey('companies.id'), index=True)
    period_end: Mapped[date] = mapped_column(Date)
    metric_code: Mapped[str] = mapped_column(String(50))
    value: Mapped[Decimal | None] = mapped_column(Numeric(30, 8))
    calculation_version: Mapped[str] = mapped_column(String(30))
    input_hash: Mapped[str] = mapped_column(String(64))
    inputs_json: Mapped[str] = mapped_column(Text)
    quality: Mapped[str] = mapped_column(String(30))
    explanation: Mapped[str] = mapped_column(Text)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class MarketObservation(Base):
    __tablename__ = 'market_observations'
    __table_args__ = (UniqueConstraint('company_id','price_date','source','content_hash'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey('companies.id'),index=True)
    price_date: Mapped[date] = mapped_column(Date)
    market_cap: Mapped[Decimal] = mapped_column(Numeric(30,8))
    source: Mapped[str] = mapped_column(String(40))
    content_hash: Mapped[str] = mapped_column(String(64))
    raw_json: Mapped[str] = mapped_column(Text)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)

class PrudentialObservation(Base):
    __tablename__ = 'prudential_observations'
    __table_args__ = (UniqueConstraint('company_id','period_end','content_hash'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey('companies.id'),index=True)
    period_end: Mapped[date] = mapped_column(Date)
    institution_code: Mapped[str] = mapped_column(String(30))
    institution_name: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(String(50))
    source_url: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    raw_json: Mapped[str] = mapped_column(Text)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)

class ScoreRule(Base):
    __tablename__ = 'score_rules'
    __table_args__ = (UniqueConstraint('sector_model','model_version'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    sector_model: Mapped[str] = mapped_column(String(30))
    model_version: Mapped[str] = mapped_column(String(40))
    rules_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)

class HealthScore(Base):
    __tablename__ = 'health_scores'
    __table_args__ = (UniqueConstraint('company_id','reference_date','rule_id','input_hash'),CheckConstraint('score IS NULL OR (score >= 0 AND score <= 100)'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey('companies.id'),index=True)
    reference_date: Mapped[date] = mapped_column(Date)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    score: Mapped[Decimal | None] = mapped_column(Numeric(5,2))
    classification: Mapped[str] = mapped_column(String(30))
    sector_model: Mapped[str] = mapped_column(String(30))
    model_version: Mapped[str] = mapped_column(String(40))
    rule_id: Mapped[int] = mapped_column(ForeignKey('score_rules.id'))
    input_hash: Mapped[str] = mapped_column(String(64))
    inputs_json: Mapped[str] = mapped_column(Text)
    alerts_json: Mapped[str] = mapped_column(Text)
    missing_json: Mapped[str] = mapped_column(Text)
    stale: Mapped[bool]

class ScoreDetail(Base):
    __tablename__ = 'score_details'
    __table_args__ = (UniqueConstraint('score_id','criterion_code'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    score_id: Mapped[int] = mapped_column(ForeignKey('health_scores.id'),index=True)
    criterion_code: Mapped[str] = mapped_column(String(50))
    metric_code: Mapped[str] = mapped_column(String(50))
    metric_value: Mapped[Decimal | None] = mapped_column(Numeric(30,8))
    weight: Mapped[Decimal] = mapped_column(Numeric(8,6))
    score: Mapped[Decimal | None] = mapped_column(Numeric(5,2))
    explanation: Mapped[str] = mapped_column(Text)


class ShareCapital(Base):
    __tablename__='share_capital'
    __table_args__=(UniqueConstraint('company_id','period_end','type','version','content_hash'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey('companies.id'),index=True)
    period_end: Mapped[date]=mapped_column(Date)
    type: Mapped[str]=mapped_column(String(3))
    version: Mapped[int]
    common_issued: Mapped[Decimal]=mapped_column(Numeric(30,0))
    preferred_issued: Mapped[Decimal]=mapped_column(Numeric(30,0))
    common_treasury: Mapped[Decimal]=mapped_column(Numeric(30,0))
    preferred_treasury: Mapped[Decimal]=mapped_column(Numeric(30,0))
    source_url: Mapped[str]=mapped_column(Text)
    content_hash: Mapped[str]=mapped_column(String(64))
    raw_json: Mapped[str]=mapped_column(Text)
    ingested_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class PortfolioSnapshot(Base):
    __tablename__='portfolio_snapshots'
    __table_args__=(UniqueConstraint('snapshot_date'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    snapshot_date: Mapped[date]=mapped_column(Date)
    captured_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    invested: Mapped[Decimal]=mapped_column(Numeric(50,16))
    market_value: Mapped[Decimal | None]=mapped_column(Numeric(50,16))
    unrealized_gain: Mapped[Decimal | None]=mapped_column(Numeric(50,16))
    complete: Mapped[bool]
    positions_json: Mapped[str]=mapped_column(Text)
    content_hash: Mapped[str]=mapped_column(String(64))

class BackupArtifact(Base):
    __tablename__='backup_artifacts'
    __table_args__=(UniqueConstraint('backup_date'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    backup_date: Mapped[date]=mapped_column(Date)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    filename: Mapped[str]=mapped_column(String(120))
    sha256: Mapped[str]=mapped_column(String(64))
    size_bytes: Mapped[int]
    uploaded: Mapped[bool]=mapped_column(default=False)
    destination_host: Mapped[str | None]=mapped_column(Text)
    manifest_json: Mapped[str]=mapped_column(Text)
    restore_verified_at: Mapped[datetime | None]=mapped_column(DateTime(timezone=True))

class IntegrityCheck(Base):
    __tablename__='integrity_checks'
    __table_args__=(UniqueConstraint('check_date'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    check_date: Mapped[date]=mapped_column(Date)
    checked_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    status: Mapped[str]=mapped_column(String(20))
    details_json: Mapped[str]=mapped_column(Text)

class AuthThrottle(Base):
    __tablename__='auth_throttle'
    client_key: Mapped[str]=mapped_column(String(64),primary_key=True)
    failures: Mapped[int]=mapped_column(default=0)
    window_started_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class SectorBenchmark(Base):
    __tablename__='sector_benchmarks'
    __table_args__=(UniqueConstraint('company_id','reference_date','calculation_version','input_hash'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    company_id: Mapped[int]=mapped_column(ForeignKey('companies.id'),index=True)
    reference_date: Mapped[date]=mapped_column(Date)
    sector: Mapped[str]=mapped_column(Text)
    calculation_version: Mapped[str]=mapped_column(String(40))
    input_hash: Mapped[str]=mapped_column(String(64))
    summary_json: Mapped[str]=mapped_column(Text)
    provenance_json: Mapped[str]=mapped_column(Text)
    calculated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class ExternalFundamentalSnapshot(Base):
    __tablename__='external_fundamental_snapshots'
    __table_args__=(UniqueConstraint('asset_id','content_hash'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    asset_id: Mapped[int]=mapped_column(ForeignKey('assets.id'),index=True)
    source_url: Mapped[str]=mapped_column(Text)
    content_hash: Mapped[str]=mapped_column(String(64))
    data_json: Mapped[str]=mapped_column(Text)
    observed_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class ManualBazin(Base):
    __tablename__='manual_bazin'
    __table_args__=(CheckConstraint('value > 0'),)
    asset_id: Mapped[int]=mapped_column(ForeignKey('assets.id'),primary_key=True)
    value: Mapped[Decimal]=mapped_column(Numeric(20,8))
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now,onupdate=now)

class AssetQuote(Base):
    """Latest delayed market quote per asset (brapi). Never stored as an official close."""
    __tablename__='asset_quotes'
    asset_id: Mapped[int]=mapped_column(ForeignKey('assets.id'),primary_key=True)
    price: Mapped[Decimal]=mapped_column(Numeric(20,8))
    change: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    change_percent: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    previous_close: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    day_high: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    day_low: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    week52_high: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    week52_low: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    volume: Mapped[Decimal | None]=mapped_column(Numeric(30,0))
    market_cap: Mapped[Decimal | None]=mapped_column(Numeric(30,8))
    quote_time: Mapped[datetime]=mapped_column(DateTime(timezone=True))
    short_name: Mapped[str | None]=mapped_column(Text)
    logo_url: Mapped[str | None]=mapped_column(Text)
    source: Mapped[str]=mapped_column(String(40),default='brapi-v2')
    fetched_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class Dividend(Base):
    __tablename__='dividends'
    __table_args__=(UniqueConstraint('asset_id','label','ex_date','payment_date','rate'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    asset_id: Mapped[int]=mapped_column(ForeignKey('assets.id'),index=True)
    label: Mapped[str]=mapped_column(String(40))
    rate: Mapped[Decimal]=mapped_column(Numeric(20,10))
    ex_date: Mapped[date | None]=mapped_column(Date)
    payment_date: Mapped[date | None]=mapped_column(Date)
    approved_on: Mapped[date | None]=mapped_column(Date)
    related_to: Mapped[str | None]=mapped_column(Text)
    source: Mapped[str]=mapped_column(String(40),default='brapi-v2')
    fetched_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class ProviderUsage(Base):
    """Monthly request accounting so the free plan quota is never exhausted by accident."""
    __tablename__='provider_usage'
    __table_args__=(UniqueConstraint('provider','period'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    provider: Mapped[str]=mapped_column(String(30))
    period: Mapped[str]=mapped_column(String(7))
    requests: Mapped[int]=mapped_column(default=0)
    remaining_reported: Mapped[int | None]
    last_status: Mapped[int | None]
    last_error: Mapped[str | None]=mapped_column(Text)
    blocked_features_json: Mapped[str]=mapped_column(Text,default='[]')
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now,onupdate=now)

class TickerCatalog(Base):
    __tablename__='ticker_catalog'
    symbol: Mapped[str]=mapped_column(String(12),primary_key=True)
    name: Mapped[str]=mapped_column(Text)
    sub_type: Mapped[str | None]=mapped_column(String(20))
    sector: Mapped[str | None]=mapped_column(Text)
    logo_url: Mapped[str | None]=mapped_column(Text)
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class TradeImport(Base):
    __tablename__='trade_imports'
    id: Mapped[int]=mapped_column(primary_key=True)
    source: Mapped[str]=mapped_column(String(30))
    filename: Mapped[str]=mapped_column(String(200))
    content_hash: Mapped[str]=mapped_column(String(64))
    rows_added: Mapped[int]
    rows_duplicate: Mapped[int]
    ignored_json: Mapped[str]=mapped_column(Text)
    imported_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class Trade(Base):
    """One purchase or sale. Keyed by ticker, not asset: old codes may no longer exist at B3."""
    __tablename__='trades'
    __table_args__=(CheckConstraint('quantity > 0'),CheckConstraint('price >= 0'),CheckConstraint('fees >= 0'),CheckConstraint("side IN ('buy','sell')"))
    id: Mapped[int]=mapped_column(primary_key=True)
    ticker: Mapped[str]=mapped_column(String(12),index=True)
    trade_date: Mapped[date]=mapped_column(Date)
    side: Mapped[str]=mapped_column(String(4))
    quantity: Mapped[Decimal]=mapped_column(Numeric(20,8))
    price: Mapped[Decimal]=mapped_column(Numeric(20,8))
    fees: Mapped[Decimal]=mapped_column(Numeric(20,8),default=Decimal(0),server_default='0')
    institution: Mapped[str | None]=mapped_column(String(200))
    source: Mapped[str]=mapped_column(String(30))
    external_id: Mapped[str]=mapped_column(String(64),unique=True)
    import_id: Mapped[int | None]=mapped_column(ForeignKey('trade_imports.id'))
    raw_json: Mapped[str | None]=mapped_column(Text)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class LedgerEvent(Base):
    """Opening balance, split/grouping (factor), bonus shares or ticker change."""
    __tablename__='ledger_events'
    __table_args__=(CheckConstraint("kind IN ('opening','split','bonus','rename')"),)
    id: Mapped[int]=mapped_column(primary_key=True)
    ticker: Mapped[str]=mapped_column(String(12),index=True)
    event_date: Mapped[date]=mapped_column(Date)
    kind: Mapped[str]=mapped_column(String(10))
    quantity: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    unit_cost: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    factor: Mapped[Decimal | None]=mapped_column(Numeric(20,8))
    target_ticker: Mapped[str | None]=mapped_column(String(12))
    note: Mapped[str | None]=mapped_column(String(300))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
