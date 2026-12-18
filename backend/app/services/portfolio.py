from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select, case
from app.models import Position, Asset, Company, Price, AssetQuote

ZONE = ZoneInfo('America/Sao_Paulo')


def latest_close(db, asset_id, price_asof):
    # Official B3 closes win over provider history for the same day.
    return db.scalar(select(Price).where(Price.asset_id == asset_id, Price.price_date <= price_asof).order_by(Price.price_date.desc(), case((Price.source == 'b3-cotahist', 1), else_=0).desc(), Price.ingested_at.desc()).limit(1))


def summary(db, price_asof=None):
    """Portfolio valuation.

    With price_asof (snapshots) only end-of-day closes are used. Without it (the
    live dashboard) a newer delayed brapi quote, when present, replaces the close.
    """
    live = price_asof is None
    price_asof = price_asof or date.today()
    from app.services.market_data import dividends_12m
    rows = []
    invested = Decimal(0)
    known_value = Decimal(0)
    day_change = Decimal(0)
    day_base = Decimal(0)
    income = Decimal(0)
    income_known = False
    for position, asset, company in db.execute(select(Position, Asset, Company).join(Asset, Position.asset_id == Asset.id).join(Company, Asset.company_id == Company.id).order_by(Asset.ticker)):
        close = latest_close(db, asset.id, price_asof)
        quote = db.get(AssetQuote, asset.id) if live else None
        price = price_date = source = price_time = None
        if close:
            price, price_date, source = close.close, close.price_date, close.source
        if quote is not None:
            moment = quote.quote_time if quote.quote_time.tzinfo else quote.quote_time.replace(tzinfo=timezone.utc)
            quote_day = moment.astimezone(ZONE).date()
            if price_date is None or quote_day >= price_date:
                price, price_date, source, price_time = quote.price, quote_day, 'brapi', moment
        cost = position.quantity * position.average_price
        value = position.quantity * price if price is not None else None
        invested += cost
        if value is not None:
            known_value += value
        change_value = change_percent = None
        if quote is not None and source == 'brapi' and quote.change is not None and price_date == datetime.now(ZONE).date():
            change_value = position.quantity * quote.change
            change_percent = quote.change_percent
            day_change += change_value
            day_base += value - change_value
        dps = dividends_12m(db, asset.id)
        position_income = position.quantity * dps if dps is not None else None
        if position_income is not None:
            income += position_income
            income_known = True
        stale = price is None or (price_asof - price_date).days > 4
        rows.append({
            'id': position.id, 'ticker': asset.ticker, 'company_id': company.id, 'company': company.name,
            'sector': company.sector, 'logo_url': quote.logo_url if quote else None,
            'ledger_managed': position.ledger_managed, 'quantity': position.quantity, 'average_price': position.average_price, 'invested': cost,
            'price': price, 'price_date': price_date, 'price_time': price_time, 'source': source, 'stale': stale,
            'market_value': value, 'unrealized_gain': value - cost if value is not None else None,
            'gain_percent': (value / cost - 1) * 100 if value is not None and cost > 0 else None,
            'day_change': change_value, 'day_change_percent': change_percent,
            'dividends_12m_per_share': dps, 'income_12m': position_income,
            'dividend_yield': dps / price * 100 if dps is not None and price else None,
        })
    complete = all(row['market_value'] is not None for row in rows)
    sectors = defaultdict(Decimal)
    for row in rows:
        row['allocation_percent'] = row['market_value'] / known_value * 100 if known_value and row['market_value'] is not None else None
        if row['market_value'] is not None:
            sectors[row['sector'] or 'Não classificado'] += row['market_value']
    by_sector = [{'sector': name, 'market_value': value, 'allocation_percent': value / known_value * 100} for name, value in sorted(sectors.items(), key=lambda item: -item[1])] if known_value else []
    gain = known_value - invested if complete else None
    return {
        'positions': rows, 'invested': invested,
        'market_value': known_value if complete else None, 'known_market_value': known_value,
        'unrealized_gain': gain, 'gain_percent': (known_value / invested - 1) * 100 if complete and invested > 0 else None,
        'day_change': day_change if day_base else None, 'day_change_percent': day_change / day_base * 100 if day_base else None,
        'income_12m': income if income_known else None,
        'complete': complete, 'allocation_partial': not complete and bool(known_value), 'by_sector': by_sector,
    }


def history(db, days=90):
    """Value of the CURRENT quantities over past closes (simulation, not historical return)."""
    positions = list(db.execute(select(Position, Asset).join(Asset, Position.asset_id == Asset.id)))
    if not positions:
        return {'points': [], 'tickers': [], 'complete': True}
    start = date.today() - timedelta(days=days)
    series = {}
    dates = set()
    for position, asset in positions:
        rows = db.execute(select(Price.price_date, Price.close, Price.source).where(Price.asset_id == asset.id, Price.price_date >= start - timedelta(days=7)).order_by(Price.price_date, case((Price.source == 'b3-cotahist', 1), else_=0))).all()
        closes = {}
        for day, close, _source in rows:
            closes[day] = close  # official close sorts last and wins
        series[asset.ticker] = (position, closes)
        dates.update(d for d in closes if d >= start)
    invested = sum((p.quantity * p.average_price for p, _ in positions), Decimal(0))
    points = []
    last = {}
    for ticker, (_position, closes) in series.items():
        before = [d for d in closes if d < start]
        if before:
            last[ticker] = (max(before), closes[max(before)])
    for day in sorted(dates):
        total = Decimal(0)
        complete = True
        for ticker, (position, closes) in series.items():
            if day in closes:
                last[ticker] = (day, closes[day])
            known = last.get(ticker)
            if known is None or (day - known[0]).days > 7:
                complete = False
                continue
            total += position.quantity * known[1]
        if complete:
            points.append({'date': day, 'market_value': total, 'invested': invested})
    return {'points': points, 'tickers': sorted(series), 'complete': bool(points), 'note': 'Simulação com as quantidades atuais aplicadas aos fechamentos anteriores; não considera compras, vendas nem proventos.'}
