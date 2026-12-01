from datetime import date
from decimal import Decimal
from sqlalchemy import select
from app.models import Position,Asset,Company,Price

def summary(db,price_asof=None):
    price_asof=price_asof or date.today()
    rows = []
    invested = Decimal(0)
    known_value = Decimal(0)
    for position, asset, company in db.execute(select(Position, Asset, Company).join(Asset, Position.asset_id == Asset.id).join(Company, Asset.company_id == Company.id)):
        price = db.scalar(select(Price).where(Price.asset_id == asset.id, Price.price_date <= price_asof).order_by(Price.price_date.desc(), Price.ingested_at.desc()).limit(1))
        cost = position.quantity * position.average_price
        value = position.quantity * price.close if price else None
        invested += cost
        if value is not None:
            known_value += value
        rows.append({'id': position.id, 'ticker': asset.ticker, 'company_id': company.id, 'company': company.name, 'quantity': position.quantity, 'average_price': position.average_price, 'invested': cost, 'price': price.close if price else None, 'price_date': price.price_date if price else None, 'source': price.source if price else None, 'stale': not price or (price_asof - price.price_date).days > 4, 'market_value': value, 'unrealized_gain': value - cost if value is not None else None})
    complete = all(row['market_value'] is not None for row in rows)
    for row in rows:
        row['allocation_percent'] = row['market_value'] / known_value * 100 if complete and known_value and row['market_value'] is not None else None
    return {'positions': rows, 'invested': invested, 'market_value': known_value if complete else None, 'known_market_value': known_value, 'unrealized_gain': known_value - invested if complete else None, 'complete': complete}

