"""Trade ledger: the portfolio derived from purchases, sales and corporate events.

Average cost follows the Brazilian convention: purchases (with fees) raise the
cost, sales reduce it proportionally and never change the average price. The
source files carry no time of day, so purchases are applied before sales of the
same date. A position typed by the user is only replaced when the ledger reaches
the same quantity, or when the user explicitly adopts the calculated one.
"""
import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta, timezone
from decimal import Decimal
from sqlalchemy import func, select
from app.models import Asset, Job, LedgerEvent, Position, TickerCatalog, Trade, TradeImport, now
from app.providers import b3_extrato
from app.providers.b3 import TICKER

STEP = Decimal('0.00000001')
ORDER = {'opening': 0, 'split': 1, 'bonus': 1, 'rename': 2, 'buy': 3, 'sell': 4}
ZERO = Decimal(0)
B3_SOURCE = 'b3-negociacao'
JOB = 'ledger_register'
# A source outage says nothing about the ticker: keep waiting and try again later.
UNAVAILABLE = 'Cadastro B3/CVM indisponível no momento'
RETRY = timedelta(minutes=30)


class LedgerError(ValueError):
    pass


@dataclass
class Entry:
    day: date
    kind: str
    ticker: str
    quantity: Decimal | None = None
    price: Decimal | None = None
    fees: Decimal = ZERO
    factor: Decimal | None = None
    target: str | None = None


@dataclass
class Holding:
    quantity: Decimal = ZERO
    cost: Decimal = ZERO
    realized: Decimal = ZERO
    error: str | None = None
    sales: list = field(default_factory=list)

    @property
    def average(self):
        return self.cost / self.quantity if self.quantity > 0 else ZERO


def compute(entries, allow_negative=False):
    """Replay all entries. allow_negative only tracks quantities, to size a missing opening balance."""
    book = defaultdict(Holding)
    for entry in sorted(entries, key=lambda e: (e.day, ORDER[e.kind])):
        holding = book[entry.ticker]
        if holding.error:
            continue
        if entry.kind in ('opening', 'bonus', 'buy'):
            holding.quantity += entry.quantity
            holding.cost += entry.quantity * entry.price + entry.fees
        elif entry.kind == 'split':
            holding.quantity *= entry.factor
        elif entry.kind == 'rename':
            target = book[entry.target]
            target.quantity += holding.quantity * entry.factor
            target.cost += holding.cost
            holding.quantity = holding.cost = ZERO
        else:
            if entry.quantity > holding.quantity and not allow_negative:
                holding.error = f'Venda de {entry.quantity.normalize():f} em {entry.day:%d/%m/%Y}, mas só havia {holding.quantity.normalize():f} na carteira calculada'
                continue
            if holding.quantity > 0:
                sold_cost = holding.cost * min(entry.quantity / holding.quantity, Decimal(1))
                result = entry.quantity * entry.price - entry.fees - sold_cost
                holding.cost -= sold_cost
                holding.realized += result
                holding.sales.append((entry.day, result))
            holding.quantity -= entry.quantity
            if holding.quantity == 0:
                holding.cost = ZERO
    return book


def load_entries(db):
    entries = [Entry(t.trade_date, t.side, t.ticker, t.quantity, t.price, t.fees) for t in db.scalars(select(Trade).order_by(Trade.id))]
    for e in db.scalars(select(LedgerEvent).order_by(LedgerEvent.id)):
        entries.append(Entry(e.event_date, e.kind, e.ticker, e.quantity, e.unit_cost, ZERO, e.factor, e.target_ticker))
    return entries


def suggest_opening(entries, ticker, quantity, average):
    """Opening balance that makes the ledger end at the registered quantity and average price."""
    days = [e.day for e in entries if e.ticker == ticker]
    if not days or any(e.ticker == ticker and e.kind == 'opening' for e in entries):
        return None
    day = min(days) - timedelta(days=1)

    def final(opening_quantity, unit_cost, **options):
        extra = Entry(day, 'opening', ticker, opening_quantity, unit_cost)
        return compute(entries + [extra], **options)[ticker]
    # Final quantity is linear in the opening quantity; final cost is linear in its cost.
    base = final(ZERO, ZERO, allow_negative=True).quantity
    slope = final(Decimal(1), ZERO, allow_negative=True).quantity - base
    if slope <= 0:
        return None
    opening = ((quantity - base) / slope).quantize(STEP)
    if opening <= 0:
        return None
    without = final(opening, ZERO)
    if without.error or without.quantity.quantize(STEP) != quantity:
        return None
    per_unit = final(opening, Decimal(1)).cost - without.cost
    if per_unit <= 0:
        return None
    unit = ((quantity * average - without.cost) / per_unit).quantize(STEP)
    return {'event_date': day, 'quantity': opening, 'unit_cost': unit if unit >= 0 else None}


def registration_errors(db):
    job = db.scalar(select(Job).where(Job.job_type == JOB, Job.status.in_(['success', 'partial', 'error'])).order_by(Job.id.desc()).limit(1))
    return dict(line.split(': ', 1) for line in (job.error_message or '').split('\n') if ': ' in line) if job else {}


def evaluate(db):
    """Status of every ticker in the ledger against the registered positions. Writes nothing."""
    entries = load_entries(db)
    book = compute(entries)
    positions = {asset.ticker: position for position, asset in db.execute(select(Position, Asset).join(Asset, Position.asset_id == Asset.id))}
    verified = set(db.scalars(select(Asset.ticker).where(Asset.verified_at.is_not(None))))
    failures = registration_errors(db)
    rows = []
    for ticker in sorted(book):
        holding, position = book[ticker], positions.get(ticker)
        quantity, average = holding.quantity.quantize(STEP), holding.average.quantize(STEP)
        row = {'ticker': ticker, 'quantity': quantity, 'average_price': average, 'realized': holding.realized, 'registered_quantity': position.quantity if position else None, 'registered_average_price': position.average_price if position else None, 'message': None, 'suggestion': None}
        if holding.error:
            row.update(status='error', message=holding.error + '. Falta uma compra anterior, um desdobramento, uma bonificação ou uma transferência.')
        elif position is None and quantity == 0:
            row['status'] = 'closed'
        elif position is None:
            waiting = failures.get(ticker) == UNAVAILABLE
            row['status'] = 'registering' if ticker in verified or waiting or ticker not in failures else 'unregistered'
            if waiting:
                row['message'] = f'{UNAVAILABLE}; nova tentativa automática em até 30 minutos.'
            if row['status'] == 'unregistered':
                row['message'] = f'{failures[ticker]}. Se a empresa mudou de código, registre a troca.'
        elif position.ledger_managed or position.quantity == quantity:
            row['status'] = 'ok'
        else:
            row.update(status='divergent', message=f'As operações somam {quantity.normalize():f}, mas a carteira tem {position.quantity.normalize():f}.')
        if position and row['status'] in ('error', 'divergent'):
            row['suggestion'] = suggest_opening(entries, ticker, position.quantity, position.average_price)
        rows.append(row)
    return rows, book


def link(position):
    if not position.ledger_managed:
        position.manual_quantity, position.manual_average_price = position.quantity, position.average_price
        position.ledger_managed = True


def reconcile(db):
    """Bring linked positions in line with the ledger. The caller commits."""
    db.flush()
    rows, _ = evaluate(db)
    assets = {asset.ticker: asset for asset in db.scalars(select(Asset))}
    positions = {p.asset_id: p for p in db.scalars(select(Position))}
    created = False
    for row in rows:
        asset = assets.get(row['ticker'])
        position = positions.get(asset.id) if asset else None
        if row['status'] == 'ok':
            link(position)
            if row['quantity'] == 0:
                db.delete(position)
            else:
                position.quantity, position.average_price = row['quantity'], row['average_price']
        elif row['status'] == 'registering' and asset and asset.verified_at:
            db.add(Position(asset_id=asset.id, quantity=row['quantity'], average_price=row['average_price'], ledger_managed=True))
            created = True
    # Undone imports: give back what the user had typed.
    known = {row['ticker'] for row in rows}
    for asset in assets.values():
        position = positions.get(asset.id)
        if position is None or not position.ledger_managed or asset.ticker in known:
            continue
        if position.manual_quantity is None:
            db.delete(position)
        else:
            position.quantity, position.average_price = position.manual_quantity, position.manual_average_price
            position.manual_quantity = position.manual_average_price = None
            position.ledger_managed = False
    if created:
        db.add(Job(job_type='initial_sync', status='queued'))
    db.flush()
    return created


def changed(db):
    """After any ledger change: reconcile now and let the worker verify new tickers with B3/CVM."""
    reconcile(db)
    if not db.scalar(select(Job.id).where(Job.job_type == JOB, Job.status == 'queued').limit(1)):
        db.add(Job(job_type=JOB, status='queued'))
    db.flush()


def register_pending(db, client):
    """Worker step: verify tickers that only exist in the ledger and create their positions."""
    from app.services.fundamentals import register_asset
    jobs = list(db.scalars(select(Job).where(Job.job_type == JOB, Job.status.in_(['queued', 'running']))))
    if not jobs:
        last = db.scalar(select(Job).where(Job.job_type == JOB).order_by(Job.id.desc()).limit(1))
        if last is None or UNAVAILABLE not in (last.error_message or ''):
            return False
        finished = last.finished_at if last.finished_at.tzinfo else last.finished_at.replace(tzinfo=timezone.utc)
        if now() - finished < RETRY:
            return False
        jobs = [Job(job_type=JOB)]
        db.add_all(jobs)
        db.flush()
    ids = [job.id for job in jobs]
    for job in jobs:
        job.status = 'running'
    db.commit()
    errors = []
    offline = False
    verified = set(db.scalars(select(Asset.ticker).where(Asset.verified_at.is_not(None))))
    for row in evaluate(db)[0]:
        if row['status'] not in ('registering', 'unregistered') or row['ticker'] in verified:
            continue
        if offline:
            errors.append(f'{row["ticker"]}: {UNAVAILABLE}')
            continue
        try:
            register_asset(db, row['ticker'], client)
            db.commit()
        except Exception as exc:
            db.rollback()
            offline = not isinstance(exc, ValueError) or 'indisponível' in str(exc)
            errors.append(f'{row["ticker"]}: ' + (UNAVAILABLE if offline else ' '.join(str(exc).split())))
    reconcile(db)
    for job in db.scalars(select(Job).where(Job.id.in_(ids))):
        job.status = 'partial' if errors else 'success'
        job.error_message = '\n'.join(errors) or None
        job.finished_at = now()
    db.commit()
    return True


def is_share(db, ticker):
    """Code ending in 11 may be a unit, a fund or an ETF: the catalog (or our registry) decides."""
    if not re.fullmatch(TICKER, ticker):
        return False
    if not ticker.endswith('11'):
        return True
    return bool(db.get(TickerCatalog, ticker) or db.scalar(select(Asset.id).where(Asset.ticker == ticker, Asset.verified_at.is_not(None))))


def import_b3(db, filename, content):
    """Add the trades of a B3 spreadsheet. Idempotent; the caller commits or rolls back (preview)."""
    trades, ignored = b3_extrato.parse(content)
    known = set(db.scalars(select(Trade.external_id)))
    before = {row['ticker']: row for row in evaluate(db)[0]}
    record = TradeImport(source=B3_SOURCE, filename=filename[:200], content_hash=hashlib.sha256(content).hexdigest(), rows_added=0, rows_duplicate=0, ignored_json='[]')
    db.add(record)
    db.flush()
    repeated = Counter()
    shares = {}
    days = []
    for item in trades:
        ticker = item['ticker']
        if ticker not in shares:
            shares[ticker] = is_share(db, ticker)
        if not shares[ticker]:
            ignored.append({'line': item['line'], 'ticker': ticker, 'date': item['trade_date'], 'reason': 'Não é ação nem unit reconhecida (fundo, ETF, BDR, direito ou recibo)'})
            continue
        quantity, price = item['quantity'].quantize(STEP), item['price'].quantize(STEP)
        key = '|'.join([B3_SOURCE, item['trade_date'].isoformat(), item['side'], ticker, item['institution'].upper(), str(quantity), str(price)])
        # Identical fills on one day are legitimate: the nth occurrence has its own identity.
        repeated[key] += 1
        external_id = hashlib.sha256(f'{key}|{repeated[key]}'.encode()).hexdigest()
        days.append(item['trade_date'])
        if external_id in known:
            record.rows_duplicate += 1
            continue
        record.rows_added += 1
        db.add(Trade(ticker=ticker, trade_date=item['trade_date'], side=item['side'], quantity=quantity, price=price, institution=item['institution'] or None, source=B3_SOURCE, external_id=external_id, import_id=record.id, raw_json=json.dumps(item, default=str, ensure_ascii=False)))
    record.ignored_json = json.dumps(ignored, default=str, ensure_ascii=False)
    added, duplicate, import_id = record.rows_added, record.rows_duplicate, record.id
    if not added:
        db.delete(record)
        import_id = None
    db.flush()
    rows, _ = evaluate(db)
    touched = [row for row in rows if row != before.get(row['ticker'])]
    if added:
        changed(db)
    return {'import_id': import_id, 'added': added, 'duplicates': duplicate, 'ignored': ignored, 'first_date': min(days, default=None), 'last_date': max(days, default=None), 'tickers': touched}


def undo_import(db, import_id):
    record = db.get(TradeImport, import_id)
    if record is None:
        raise LedgerError('Importação não encontrada')
    for trade in db.scalars(select(Trade).where(Trade.import_id == import_id)):
        db.delete(trade)
    db.flush()
    db.delete(record)
    changed(db)


def adopt(db, ticker):
    """The user confirms that the calculated position is right and the typed one is not."""
    row = next((r for r in evaluate(db)[0] if r['ticker'] == ticker), None)
    if row is None or row['status'] != 'divergent':
        raise LedgerError('Não há divergência a resolver nesta ação')
    link(db.scalar(select(Position).join(Asset).where(Asset.ticker == ticker)))
    changed(db)


def overview(db):
    rows, book = evaluate(db)
    months = defaultdict(lambda: {'bought': ZERO, 'sold': ZERO, 'realized': ZERO})
    by_ticker = defaultdict(lambda: {'bought': ZERO, 'sold': ZERO, 'trades': 0})
    for trade in db.scalars(select(Trade)):
        value = trade.quantity * trade.price + (trade.fees if trade.side == 'buy' else -trade.fees)
        side = 'bought' if trade.side == 'buy' else 'sold'
        months[trade.trade_date.strftime('%Y-%m')][side] += value
        by_ticker[trade.ticker][side] += value
        by_ticker[trade.ticker]['trades'] += 1
    for holding in book.values():
        for day, result in holding.sales:
            months[day.strftime('%Y-%m')]['realized'] += result
    for row in rows:
        totals = by_ticker[row['ticker']]
        row.update(totals, net=totals['bought'] - totals['sold'])
    bought = sum((m['bought'] for m in months.values()), ZERO)
    sold = sum((m['sold'] for m in months.values()), ZERO)
    events = [{'id': e.id, 'ticker': e.ticker, 'event_date': e.event_date, 'kind': e.kind, 'quantity': e.quantity, 'unit_cost': e.unit_cost, 'factor': e.factor, 'target_ticker': e.target_ticker, 'note': e.note} for e in db.scalars(select(LedgerEvent).order_by(LedgerEvent.event_date.desc(), LedgerEvent.id.desc()))]
    imports = [{'id': i.id, 'filename': i.filename, 'imported_at': i.imported_at, 'added': i.rows_added, 'duplicates': i.rows_duplicate, 'ignored': json.loads(i.ignored_json)} for i in db.scalars(select(TradeImport).order_by(TradeImport.id.desc()))]
    return {
        'bought': bought, 'sold': sold, 'net': bought - sold,
        'realized': sum((h.realized for h in book.values()), ZERO),
        # Results of a ticker with a pending problem are not final.
        'complete': all(r['status'] in ('ok', 'closed') for r in rows),
        'first_date': db.scalar(select(func.min(Trade.trade_date))), 'last_date': db.scalar(select(func.max(Trade.trade_date))),
        'trade_count': db.scalar(select(func.count()).select_from(Trade)),
        'without_fees': db.scalar(select(func.count()).select_from(Trade).where(Trade.fees == 0)),
        'registering': db.scalar(select(Job.id).where(Job.job_type == JOB, Job.status.in_(['queued', 'running'])).limit(1)) is not None,
        'months': [{'month': month, **values, 'net': values['bought'] - values['sold']} for month, values in sorted(months.items())],
        'tickers': rows, 'events': events, 'imports': imports,
    }
