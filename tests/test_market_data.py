import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / 'backend'))
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import httpx
import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Company, Asset, Position, Price, AssetQuote, MarketObservation, Dividend, FinancialMetric, ProviderUsage
from app.providers import brapi
from app.providers.b3 import equity_isin
from app.services import market_data
from app.services.portfolio import summary, history
from app.services.scoring.engine import evaluate_company

ZONE = ZoneInfo('America/Sao_Paulo')


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv('BRAPI_TOKEN', 'test-token')
    monkeypatch.delenv('BRAPI_PLAN', raising=False)
    market_data._attempts.clear()
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        company = Company(name='Petrobras', sector='Petróleo e Gás', cnpj='33000167000101', cvm_code='9512')
        session.add(company)
        session.flush()
        for ticker, quantity, average in [('PETR4', '100', '30'), ('PETR3', '10', '40')]:
            asset = Asset(company_id=company.id, ticker=ticker, share_class='PN', isin='BRPETRACNPR6')
            session.add(asset)
            session.flush()
            session.add(Position(asset_id=asset.id, quantity=Decimal(quantity), average_price=Decimal(average)))
        session.commit()
        yield session
    engine.dispose()


def quote_item(ticker, price='35.5', change='0.5', percent='1.43', cap='500000000000', when=None):
    when = when or datetime.now(timezone.utc) - timedelta(minutes=30)
    return {'requestedSymbol': ticker, 'symbol': ticker, 'changed': False, 'data': {'currency': 'BRL', 'regularMarketPrice': price, 'regularMarketChange': change, 'regularMarketChangePercent': percent, 'regularMarketPreviousClose': '35.0', 'regularMarketTime': when.isoformat(), 'marketCap': cap, 'logourl': 'https://icons.example/' + ticker + '.svg', 'shortName': ticker}}


def client_for(handler):
    calls = []

    def wrapped(request):
        calls.append(request)
        return handler(request)
    return httpx.Client(transport=httpx.MockTransport(wrapped)), calls


def test_equity_isin_accepts_units_only_with_deposit_certificate_type():
    assert equity_isin('TAEE11', 'BRTAEECDAM10')
    assert not equity_isin('TAEE11', 'BRTAEEACNOR9')
    assert equity_isin('PETR4', 'BRPETRACNPR6')
    assert not equity_isin('PETR4', 'BRTAEECDAM10')


def test_free_plan_sends_one_symbol_per_request_with_bearer_token(db):
    def handler(request):
        symbol = request.url.params['symbols']
        return httpx.Response(200, json={'results': [quote_item(symbol)]})
    client, calls = client_for(handler)
    updated, errors = market_data.refresh_quotes(db, client)
    assert updated == ['PETR3', 'PETR4'] and errors == []
    assert [c.url.params['symbols'] for c in calls] == ['PETR3', 'PETR4']
    assert all(c.headers['Authorization'] == 'Bearer test-token' for c in calls)
    assert db.scalar(select(ProviderUsage.requests)) == 2
    # Market cap is recorded once per company and day, updated in place.
    market_data.refresh_quotes(db, client)
    assert db.scalar(select(func.count()).select_from(MarketObservation)) == 1


def test_pro_plan_batches_symbols(db, monkeypatch):
    monkeypatch.setenv('BRAPI_PLAN', 'pro')

    def handler(request):
        return httpx.Response(200, json={'results': [quote_item(s) for s in request.url.params['symbols'].split(',')]})
    client, calls = client_for(handler)
    updated, _ = market_data.refresh_quotes(db, client)
    assert len(calls) == 1 and updated == ['PETR3', 'PETR4']


def test_quota_reserve_blocks_automatic_but_not_manual_calls(db):
    record = brapi.usage_record(db)
    record.requests = 905  # free plan: 1,000 per month, 10% reserve
    db.commit()
    client, calls = client_for(lambda r: httpx.Response(200, json={'results': [quote_item(r.url.params['symbols'])]}))
    updated, errors = market_data.refresh_quotes(db, client)
    assert updated == [] and calls == [] and 'Cota' in errors[0]
    updated, _ = market_data.refresh_quotes(db, client, manual=True)
    assert updated == ['PETR3', 'PETR4']


def test_short_window_rate_limit_header_does_not_consume_monthly_quota(db):
    def handler(request):
        return httpx.Response(200, headers={'RateLimit-Limit': '20', 'RateLimit-Remaining': '20', 'RateLimit-Reset': '60'}, json={'results': [quote_item(request.url.params['symbols'])]})
    client, calls = client_for(handler)
    for _ in range(2):
        updated, errors = market_data.refresh_quotes(db, client)
        assert updated == ['PETR3', 'PETR4'] and errors == []
    assert len(calls) == 4
    assert brapi.budget(db)['remaining'] == 996


def test_reported_plan_balance_limits_budget_until_it_expires(db):
    def handler(request):
        return httpx.Response(200, headers={'RateLimit-Limit': '1000', 'RateLimit-Remaining': '50'}, json={'results': [quote_item(request.url.params['symbols'])]})
    client, _ = client_for(handler)
    brapi.Brapi(db, client).quotes(['PETR4'])
    record = brapi.usage_record(db)
    info = brapi.budget(db)
    assert info['remaining'] == 50 and info['spendable'] == 0
    # The quota may have renewed on the billing date: a day later, probe again.
    record.updated_at = datetime.now(timezone.utc) - timedelta(hours=25)
    db.commit()
    assert brapi.budget(db)['spendable'] > 0


def test_rate_limited_refresh_waits_before_retrying(db, monkeypatch):
    monkeypatch.setattr(market_data, 'catalog_stale', lambda db: False)
    monkeypatch.setattr(market_data, 'needs_history', lambda db, asset: False)
    client, calls = client_for(lambda request: httpx.Response(429))
    start = datetime(2026, 12, 2, 19, 0, tzinfo=ZONE)
    for minutes, expected in [(0, 1), (1, 1), (29, 1), (30, 2)]:
        market_data.tick(db, client, start + timedelta(minutes=minutes))
        assert len(calls) == expected


def test_plan_restriction_is_remembered(db):
    client, calls = client_for(lambda r: httpx.Response(403, json={'error': True}))
    asset = db.scalar(select(Asset).where(Asset.ticker == 'PETR4'))
    with pytest.raises(brapi.PlanRestriction):
        market_data.sync_dividends(db, client, asset)
    with pytest.raises(brapi.PlanRestriction):
        market_data.sync_dividends(db, client, asset)
    assert len(calls) == 1 and 'dividends' in brapi.blocked_features(db)


def test_renamed_ticker_is_not_stored(db):
    def handler(request):
        item = quote_item(request.url.params['symbols'])
        item['changed'] = True
        return httpx.Response(200, json={'results': [item]})
    client, _ = client_for(handler)
    updated, errors = market_data.refresh_quotes(db, client)
    assert updated == [] and len(errors) == 2 and db.scalar(select(func.count()).select_from(AssetQuote)) == 0


def test_without_token_nothing_is_requested(db, monkeypatch):
    monkeypatch.delenv('BRAPI_TOKEN')
    client, calls = client_for(lambda r: httpx.Response(500))
    updated, errors = market_data.refresh_quotes(db, client)
    assert updated == [] and calls == [] and 'BRAPI_TOKEN' in errors[0]
    assert not market_data.quotes_due(db)


def test_live_quote_replaces_older_close_but_not_snapshots(db):
    asset = db.scalar(select(Asset).where(Asset.ticker == 'PETR4'))
    other = db.scalar(select(Asset).where(Asset.ticker == 'PETR3'))
    yesterday = datetime.now(ZONE).date() - timedelta(days=1)
    db.add_all([Price(asset_id=asset.id, price_date=yesterday, close=Decimal('35'), source='b3-cotahist'), Price(asset_id=other.id, price_date=yesterday, close=Decimal('38'), source='b3-cotahist')])
    db.commit()
    market_data.store_quote(db, asset, brapi.parse_quote(quote_item('PETR4', price='36', change='1', percent='2.857', when=datetime.now(timezone.utc))))
    db.commit()
    live = summary(db)
    row = next(p for p in live['positions'] if p['ticker'] == 'PETR4')
    assert row['price'] == Decimal('36') and row['source'] == 'brapi' and row['day_change'] == Decimal('100')
    assert row['gain_percent'] == Decimal('20')
    assert live['complete'] and live['day_change'] == Decimal('100')
    closes = summary(db, datetime.now(ZONE).date())
    assert next(p for p in closes['positions'] if p['ticker'] == 'PETR4')['price'] == Decimal('35')
    assert live['by_sector'][0]['sector'] == 'Petróleo e Gás'


def test_history_backfill_and_simulated_portfolio_history(db):
    today = datetime.now(ZONE).date()
    days = [today - timedelta(days=n) for n in (10, 9, 8)]

    def handler(request):
        symbol = request.url.params['symbols']
        assert request.url.params['range'] == '3mo'
        points = [{'date': int(datetime.combine(d, datetime.min.time(), ZONE).replace(hour=12).timestamp()), 'close': 10 + i, 'adjustedClose': 9 + i} for i, d in enumerate(days)]
        return httpx.Response(200, json={'results': [{'requestedSymbol': symbol, 'symbol': symbol, 'data': {'historicalDataPrice': points}}]})
    client, _ = client_for(handler)
    for asset in db.scalars(select(Asset)):
        assert market_data.backfill_history(db, client, asset) == 3
        assert market_data.backfill_history(db, client, asset) == 0
        assert not market_data.needs_history(db, asset)
    result = history(db, 30)
    assert [p['date'] for p in result['points']] == days
    assert result['points'][0]['market_value'] == Decimal(110 * 10)
    assert result['points'][-1]['invested'] == Decimal(3400)


def test_dividends_feed_income_and_yield(db):
    asset = db.scalar(select(Asset).where(Asset.ticker == 'PETR4'))
    today = date.today()
    db.add_all([Dividend(asset_id=asset.id, label='DIVIDENDO', rate=Decimal('1.5'), ex_date=today - timedelta(days=30)), Dividend(asset_id=asset.id, label='JCP', rate=Decimal('0.5'), ex_date=today - timedelta(days=400)), Price(asset_id=asset.id, price_date=today, close=Decimal('20'), source='b3-cotahist')])
    db.commit()
    assert market_data.dividends_12m(db, asset.id) == Decimal('1.5')
    row = next(p for p in summary(db)['positions'] if p['ticker'] == 'PETR4')
    assert row['income_12m'] == Decimal('150') and row['dividend_yield'] == Decimal('7.5')
    other = db.scalar(select(Asset).where(Asset.ticker == 'PETR3'))
    assert market_data.dividends_12m(db, other.id) is None


def test_refresh_interval_adapts_to_budget(db, monkeypatch):
    moment = datetime(2026, 12, 2, 11, 0, tzinfo=ZONE)
    # Free plan, 2 assets, 900 spendable over 30 days -> 30/day -> 14 sessions -> 37 min.
    assert market_data.refresh_interval(db, 2, moment) == 37
    monkeypatch.setenv('BRAPI_PLAN', 'pro')
    assert market_data.refresh_interval(db, 2, moment) == 5


def test_industrial_score_is_partial_without_market_data(db):
    company = db.scalar(select(Company))
    end = date(2026, 9, 30)
    for code, value in {'roe': '0.2', 'roic': '0.15', 'net_debt_ebitda': '1.5', 'interest_coverage': '8', 'fcf_margin': '0.15', 'cash_conversion': '1.5', 'revenue_growth': '0.15', 'income_growth': '0.3', 'parent_income_ttm': '100', 'ebitda_ttm': '50', 'net_debt': '10'}.items():
        db.add(FinancialMetric(company_id=company.id, period_end=end, metric_code=code, value=Decimal(value), calculation_version='t', input_hash=code, inputs_json='{}', quality='valid', explanation='t'))
    db.commit()
    result = evaluate_company(db, company.id, date(2026, 11, 30))
    payload = json.loads(result.inputs_json)
    assert set(json.loads(result.missing_json)) == {'price_earnings', 'ev_ebitda'}
    assert Decimal(payload['coverage']) == Decimal('0.90')
    # Every available criterion scores 85/100/100...; result is the weighted mean of covered criteria only.
    assert result.score is not None and Decimal('85') <= result.score <= Decimal('100')
