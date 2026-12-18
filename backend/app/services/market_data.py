"""Budget-aware market data from brapi: delayed quotes, daily history, dividends and ticker search.

Official B3 COTAHIST closes stay the reference for snapshots. brapi adds what the
free files cannot: an intraday (delayed) price, market capitalization, a price
history from the first day a position is registered and, on paid plans, dividends.
Every automatic call respects the monthly quota computed in providers.brapi.budget.
"""
import hashlib
import math
from datetime import date, datetime, timedelta, time, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select, func
from app.models import Asset, AssetQuote, Dividend, MarketObservation, Position, Price, TickerCatalog, now
from app.providers import brapi
from app.providers.brapi import Brapi, ProviderError, QuotaExceeded, PlanRestriction

ZONE = ZoneInfo('America/Sao_Paulo')
OPEN, CLOSE = time(10, 0), time(18, 30)
HISTORY_SOURCE = 'brapi-historico'
# Last automatic attempt per (kind, asset): an empty answer must not be retried every minute.
_attempts = {}


def attempt_allowed(kind, asset_id, moment, hours=24):
    previous = _attempts.get((kind, asset_id))
    if previous is not None and moment - previous < timedelta(hours=hours):
        return False
    _attempts[(kind, asset_id)] = moment
    return True


def held_assets(db):
    return list(db.scalars(select(Asset).join(Position, Position.asset_id == Asset.id).order_by(Asset.ticker)))


def market_open(moment):
    local = moment.astimezone(ZONE)
    return local.weekday() < 5 and OPEN <= local.time() <= CLOSE


def refresh_interval(db, count, moment=None):
    """Minutes between automatic refreshes so the daily share of the quota is never exceeded."""
    if count == 0:
        return None
    info = brapi.budget(db, moment)
    batches = math.ceil(count / brapi.plan()['per_request'])
    if info['daily'] < batches:
        return None
    # One refresh after the close is always reserved; the rest are spread over the session.
    sessions = max(1, info['daily'] // batches - 1)
    minutes = (datetime.combine(date.today(), CLOSE) - datetime.combine(date.today(), OPEN)).seconds // 60
    return max(brapi.plan()['refresh_minutes'], math.ceil(minutes / sessions))


def last_fetch(db):
    return db.scalar(select(func.max(AssetQuote.fetched_at)))


def quotes_due(db, moment=None):
    moment = moment or datetime.now(ZONE)
    assets = held_assets(db)
    if not brapi.token() or not assets:
        return False
    latest = last_fetch(db)
    if latest is not None and latest.tzinfo is None:
        latest = latest.replace(tzinfo=timezone.utc)
    local = moment.astimezone(ZONE)
    if market_open(moment):
        interval = refresh_interval(db, len(assets), moment)
        return interval is not None and (latest is None or moment - latest >= timedelta(minutes=interval))
    # Outside the session: one refresh after the close to record the final price and market cap.
    if local.weekday() < 5 and local.time() > CLOSE:
        closing = datetime.combine(local.date(), CLOSE, ZONE)
        return latest is None or latest < closing
    return latest is None


def store_quote(db, asset, data):
    record = db.get(AssetQuote, asset.id) or AssetQuote(asset_id=asset.id)
    for key in ['price', 'change', 'change_percent', 'previous_close', 'day_high', 'day_low', 'week52_high', 'week52_low', 'volume', 'market_cap', 'quote_time', 'short_name', 'logo_url']:
        setattr(record, key, data[key])
    record.source = 'brapi-v2'
    record.fetched_at = now()
    db.add(record)
    if data['market_cap'] is not None:
        # Same auditable table that valuation and health scores already read.
        day = data['quote_time'].astimezone(ZONE).date()
        # One observation per company and day, updated in place, so intraday refreshes
        # do not look like new valuation inputs to the health score.
        fingerprint = hashlib.sha256(data['raw_json'].encode()).hexdigest()
        existing = db.scalar(select(MarketObservation).where(MarketObservation.company_id == asset.company_id, MarketObservation.price_date == day, MarketObservation.source == 'brapi-v2').order_by(MarketObservation.id.desc()).limit(1))
        if existing is None:
            db.add(MarketObservation(company_id=asset.company_id, price_date=day, market_cap=data['market_cap'], source='brapi-v2', content_hash=fingerprint, raw_json=data['raw_json']))
        elif existing.content_hash != fingerprint:
            existing.market_cap, existing.content_hash, existing.raw_json, existing.ingested_at = data['market_cap'], fingerprint, data['raw_json'], now()


def refresh_quotes(db, client, *, manual=False, assets=None):
    """Fetch delayed quotes for held assets. Returns (updated tickers, errors)."""
    assets = assets if assets is not None else held_assets(db)
    if not assets:
        return [], []
    if not brapi.token():
        return [], ['brapi: configure BRAPI_TOKEN para cotações durante o pregão']
    by_ticker = {a.ticker: a for a in assets}
    try:
        quotes, failures = Brapi(db, client, manual=manual).quotes(list(by_ticker))
    except (QuotaExceeded, PlanRestriction) as exc:
        return [], [f'brapi: {exc}']
    for ticker, data in quotes.items():
        store_quote(db, by_ticker[ticker], data)
    db.commit()
    return sorted(quotes), [f'{ticker}: {message}' for ticker, message in sorted(failures.items())]


def needs_history(db, asset):
    return not db.scalar(select(Price.id).where(Price.asset_id == asset.id, Price.source == HISTORY_SOURCE).limit(1))


def backfill_history(db, client, asset, *, manual=False):
    """Daily closes for the plan's history window, so charts work from the first day."""
    rows = Brapi(db, client, manual=manual).history(asset.ticker)
    existing = set(db.scalars(select(Price.price_date).where(Price.asset_id == asset.id, Price.source == HISTORY_SOURCE)))
    today = datetime.now(ZONE).date()
    added = 0
    for row in rows:
        if row['date'] in existing or row['date'] >= today:
            continue
        db.add(Price(asset_id=asset.id, price_date=row['date'], close=row['close'], adjusted_close=row['adjusted_close'], source=HISTORY_SOURCE, source_url=brapi.BASE + '/v2/stocks/historical'))
        added += 1
    db.commit()
    return added


def sync_dividends(db, client, asset, *, manual=False):
    start = datetime.now(ZONE).date() - timedelta(days=5 * 366)
    rows = Brapi(db, client, manual=manual).dividends(asset.ticker, start)
    added = 0
    for row in rows:
        exists = db.scalar(select(Dividend.id).where(Dividend.asset_id == asset.id, Dividend.label == row['label'], Dividend.ex_date == row['ex_date'], Dividend.payment_date == row['payment_date'], Dividend.rate == row['rate']))
        if exists:
            continue
        db.add(Dividend(asset_id=asset.id, **row))
        added += 1
    db.commit()
    return added


def dividends_due(db, asset, today):
    if not brapi.plan()['dividends'] or 'dividends' in brapi.blocked_features(db):
        return False
    latest = db.scalar(select(func.max(Dividend.fetched_at)).where(Dividend.asset_id == asset.id))
    if latest is None:
        return True
    return (today - latest.date()).days >= 7


def sync_catalog(db, client):
    rows = Brapi(db, client).catalog()
    if not rows:
        return 0
    known = {r.symbol: r for r in db.scalars(select(TickerCatalog))}
    for row in rows:
        record = known.get(row['symbol']) or TickerCatalog(symbol=row['symbol'])
        record.name = row['name'][:300]
        record.sub_type = row['sub_type']
        record.sector = row['sector']
        record.logo_url = row['logo_url']
        record.updated_at = now()
        db.add(record)
    db.commit()
    return len(rows)


def catalog_stale(db):
    latest = db.scalar(select(func.max(TickerCatalog.updated_at)))
    if latest is None:
        return True
    if latest.tzinfo is None:
        latest = latest.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - latest > timedelta(days=7)


def on_new_position(db, client, asset):
    """Best effort right after registration: price now and a chart from day one."""
    if not brapi.token():
        return []
    errors = []
    _, failures = refresh_quotes(db, client, manual=True, assets=[asset])
    errors.extend(failures)
    try:
        if needs_history(db, asset):
            backfill_history(db, client, asset, manual=True)
    except ProviderError as exc:
        db.rollback()
        errors.append(f'{asset.ticker}: histórico brapi: {exc}')
    return errors


def tick(db, client, moment=None):
    """Called every worker loop. Cheap when nothing is due."""
    errors = []
    current = moment or datetime.now(ZONE)
    today = current.astimezone(ZONE).date()
    if catalog_stale(db) and attempt_allowed('catalog', 0, current, hours=6):
        try:
            sync_catalog(db, client)
        except Exception as exc:
            db.rollback()
            errors.append(f'catálogo de tickers: {type(exc).__name__}')
    if not brapi.token():
        return errors
    # A failed or rate-limited refresh leaves quotes due; wait one plan interval before retrying.
    if quotes_due(db, moment) and attempt_allowed('quotes', 0, current, hours=brapi.plan()['refresh_minutes'] / 60):
        errors.extend(refresh_quotes(db, client)[1])
    for asset in held_assets(db):
        try:
            if needs_history(db, asset) and attempt_allowed('history', asset.id, current):
                backfill_history(db, client, asset)
            if dividends_due(db, asset, today) and attempt_allowed('dividends', asset.id, current, hours=24 * 7):
                sync_dividends(db, client, asset)
        except (QuotaExceeded, PlanRestriction):
            db.rollback()
            continue
        except Exception as exc:
            db.rollback()
            errors.append(f'{asset.ticker}: {exc if isinstance(exc, ValueError) else type(exc).__name__}')
    return errors


def dividends_12m(db, asset_id, today=None):
    """Cash dividends per share with ex-date in the last 12 months (None when never collected)."""
    today = today or date.today()
    if not db.scalar(select(Dividend.id).where(Dividend.asset_id == asset_id).limit(1)):
        return None
    start = today - timedelta(days=365)
    rows = db.scalars(select(Dividend).where(Dividend.asset_id == asset_id))
    total = Decimal(0)
    for row in rows:
        day = row.ex_date or row.payment_date
        if day is not None and start < day <= today:
            total += row.rate
    return total
