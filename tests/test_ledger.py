import base64
import io
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / 'backend'))
import pytest
from openpyxl import Workbook
from sqlalchemy import func, select
from app.models import Asset, Company, Job, Position, TickerCatalog, Trade
from app.providers.b3_extrato import ExtratoError, parse
from app.services import ledger
from app.services.ledger import Entry, compute, suggest_opening
from test_portfolio import client  # noqa: F401 - shared API fixture

D = Decimal
HEADER = ['Data do Negócio', 'Tipo de Movimentação', 'Mercado', 'Prazo/Vencimento', 'Instituição', 'Código de Negociação', 'Quantidade', 'Preço', 'Valor']
BROKER = 'SANTANDER CCVM S/A'


def row(day, side, ticker, quantity, price, market='Mercado à Vista', broker=BROKER):
    return [day, side, market, '-', broker, ticker, quantity, price, round(quantity * price, 2)]


def sheet(*rows, header=HEADER):
    book = Workbook()
    book.active.title = 'Negociação'
    book.active.append(header)
    for item in rows:
        book.active.append(item)
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def send(client, content, confirm=True):
    return client.post('/api/v1/ledger/import', json={'filename': 'negociacao.xlsx', 'content_base64': base64.b64encode(content).decode(), 'confirm': confirm})


def add_position(client, ticker, quantity, average):
    response = client.post('/api/v1/positions', json={'ticker': ticker, 'quantity': quantity, 'average_price': average})
    assert response.status_code == 201
    return response.json()['id']


def positions(client):
    return {p['ticker']: p for p in client.get('/api/v1/portfolio').json()['positions']}


def status(client, ticker):
    return next(t for t in client.get('/api/v1/ledger').json()['tickers'] if t['ticker'] == ticker)


def entry(day, kind, quantity=None, price=None, ticker='PETR4', **options):
    return Entry(date(2025, 1, day), kind, ticker, D(quantity) if quantity else None, D(price) if price else None, **options)


# --- engine -----------------------------------------------------------------

def test_average_price_includes_fees_and_sales_do_not_change_it():
    holding = compute([entry(1, 'buy', '100', '10', fees=D('5')), entry(2, 'buy', '100', '20', fees=D('5')), entry(3, 'sell', '50', '30', fees=D('2'))])['PETR4']
    assert holding.quantity == 150 and holding.average == D('15.05')
    assert holding.realized == 50 * 30 - 2 - 50 * D('15.05')


def test_full_sale_resets_cost_before_new_purchase():
    holding = compute([entry(1, 'buy', '3', '10'), entry(2, 'sell', '3', '12'), entry(3, 'buy', '7', '20')])['PETR4']
    assert (holding.quantity, holding.average, holding.realized) == (7, 20, 6)


def test_same_day_purchase_is_applied_before_sale():
    assert compute([entry(1, 'sell', '10', '11'), entry(1, 'buy', '10', '10')])['PETR4'].error is None


def test_split_bonus_and_rename_keep_total_cost():
    book = compute([
        entry(1, 'buy', '100', '40', ticker='ELET3'),
        entry(2, 'split', ticker='ELET3', factor=D(2)),
        entry(3, 'bonus', '20', '5', ticker='ELET3'),
        entry(4, 'rename', ticker='ELET3', factor=D(1), target='AXIA3'),
        entry(5, 'buy', '80', '30', ticker='AXIA3'),
    ])
    assert book['ELET3'].quantity == 0
    assert book['AXIA3'].quantity == 300 and book['AXIA3'].cost == 4000 + 100 + 2400


def test_overselling_is_reported_and_not_hidden():
    holding = compute([entry(1, 'buy', '10', '10'), entry(2, 'sell', '15', '10'), entry(3, 'buy', '50', '10')])['PETR4']
    assert '15' in holding.error and holding.quantity == 10


@pytest.mark.parametrize('entries', [
    [entry(5, 'buy', '50', '30')],
    [entry(5, 'sell', '40', '30'), entry(6, 'buy', '50', '33.33')],
    [entry(5, 'split', factor=D(2)), entry(6, 'sell', '40', '9')],
])
def test_suggested_opening_reaches_registered_position(entries):
    found = suggest_opening(entries, 'PETR4', D(160), D('21.50'))
    opening = Entry(found['event_date'], 'opening', 'PETR4', found['quantity'], found['unit_cost'])
    holding = compute(entries + [opening])['PETR4']
    assert holding.error is None and holding.quantity == 160
    assert abs(holding.average - D('21.50')) < D('0.0000001')


# --- B3 spreadsheet ---------------------------------------------------------

def test_parser_merges_fractional_code_and_lists_other_markets():
    trades, ignored = parse(sheet(
        row('15/03/2023', 'Compra', 'PETR4F', 7, 25.31, market='Mercado Fracionário'),
        row(datetime(2023, 3, 16), 'Venda', 'PETR4', 100, 26.4),
        row('17/03/2023', 'Compra', 'PETRC260', 100, 0.5, market='Opção de Compra'),
    ))
    assert [(t['ticker'], t['side'], t['quantity'], t['price']) for t in trades] == [('PETR4', 'buy', 7, D('25.31')), ('PETR4', 'sell', 100, D('26.4'))]
    assert trades[0]['trade_date'] == date(2023, 3, 15)
    assert [i['ticker'] for i in ignored] == ['PETRC260']


def test_parser_reads_brazilian_text_numbers():
    item = row('15/03/2023', 'Compra', 'PETR4', 1, 1)
    item[6:] = ['1.000', 'R$ 1.234,56', 'R$ 1.234.560,00']
    with pytest.raises(ExtratoError, match='ambíguo'):
        parse(sheet(item))
    item[6] = '1000'
    assert parse(sheet(item))[0][0]['price'] == D('1234.56')


@pytest.mark.parametrize('change,message', [
    ({1: 'Doação'}, 'Linha 3'),
    ({7: None}, 'Linha 3'),
    ({8: 999.0}, 'não confere'),
    ({0: (date.today() + timedelta(days=2)).strftime('%d/%m/%Y')}, 'futuro'),
])
def test_one_bad_row_rejects_the_whole_file(change, message):
    bad = row('16/03/2023', 'Compra', 'PETR4', 10, 20.0)
    for index, value in change.items():
        bad[index] = value
    with pytest.raises(ExtratoError, match=message):
        parse(sheet(row('15/03/2023', 'Compra', 'PETR4', 10, 20.0), bad))


def test_wrong_report_and_non_spreadsheet_have_clear_messages():
    with pytest.raises(ExtratoError, match='Movimentação'):
        parse(sheet(header=['Entrada/Saída', 'Data', 'Movimentação', 'Produto', 'Instituição', 'Quantidade']))
    with pytest.raises(ExtratoError, match='xlsx'):
        parse(b'nao e planilha')


# --- API --------------------------------------------------------------------

def test_preview_changes_nothing_and_confirm_links_matching_position(client):
    add_position(client, 'PETR4', '100', '32.50')
    content = sheet(row('10/01/2023', 'Compra', 'PETR4', 60, 30.0), row('10/02/2023', 'Compra', 'PETR4', 40, 35.0))
    preview = send(client, content, confirm=False).json()
    assert preview['added'] == 2 and preview['confirmed'] is False
    assert D(preview['tickers'][0]['registered_average_price']) == D('32.5') and D(preview['tickers'][0]['average_price']) == 32
    assert client.get('/api/v1/ledger').json()['trade_count'] == 0
    assert positions(client)['PETR4']['ledger_managed'] is False
    assert send(client, content).json()['added'] == 2
    position = positions(client)['PETR4']
    assert position['ledger_managed'] is True and D(position['average_price']) == 32
    assert client.patch(f'/api/v1/positions/{position["id"]}', json={'quantity': '1'}).status_code == 409
    assert client.delete(f'/api/v1/positions/{position["id"]}').status_code == 409


def test_reimport_and_overlapping_periods_do_not_duplicate_but_identical_fills_count(client):
    same = row('10/01/2023', 'Compra', 'PETR4', 10, 30.0)
    assert send(client, sheet(same, same)).json()['added'] == 2
    again = send(client, sheet(same, same, row('11/01/2023', 'Compra', 'PETR4', 5, 30.0))).json()
    assert (again['added'], again['duplicates']) == (1, 2)
    third = send(client, sheet(same, same)).json()
    assert (third['added'], third['duplicates'], third['import_id']) == (0, 2, None)
    data = client.get('/api/v1/ledger').json()
    assert data['trade_count'] == 3 and len(data['imports']) == 2


def test_undo_restores_the_typed_position(client):
    add_position(client, 'PETR4', '10', '99')
    import_id = send(client, sheet(row('10/01/2023', 'Compra', 'PETR4', 10, 30.0))).json()['import_id']
    assert D(positions(client)['PETR4']['average_price']) == 30
    assert client.delete(f'/api/v1/ledger/imports/{import_id}').status_code == 204
    position = positions(client)['PETR4']
    assert D(position['average_price']) == 99 and position['ledger_managed'] is False
    assert client.delete(f'/api/v1/ledger/imports/{import_id}').status_code == 404


def test_divergent_quantity_is_pending_until_opening_balance(client):
    add_position(client, 'PETR4', '150', '20')
    send(client, sheet(row('10/01/2023', 'Compra', 'PETR4', 50, 30.0)))
    pending = status(client, 'PETR4')
    assert pending['status'] == 'divergent' and D(positions(client)['PETR4']['average_price']) == 20
    suggestion = pending['suggestion']
    assert D(suggestion['quantity']) == 100 and D(suggestion['unit_cost']) == 15
    event = client.post('/api/v1/ledger/events', json={'ticker': 'PETR4', 'kind': 'opening', **suggestion})
    assert event.status_code == 201
    assert status(client, 'PETR4')['status'] == 'ok'
    position = positions(client)['PETR4']
    assert position['ledger_managed'] is True and D(position['quantity']) == 150 and D(position['average_price']) == 20


def test_user_can_adopt_calculated_position(client):
    add_position(client, 'PETR4', '150', '20')
    send(client, sheet(row('10/01/2023', 'Compra', 'PETR4', 50, 30.0)))
    assert client.post('/api/v1/ledger/adopt/PETR4').status_code == 204
    assert D(positions(client)['PETR4']['quantity']) == 50
    assert client.post('/api/v1/ledger/adopt/PETR4').status_code == 409


def test_monthly_contributions_and_realized_result(client):
    add_position(client, 'PETR4', '60', '30')
    send(client, sheet(row('10/01/2023', 'Compra', 'PETR4', 100, 30.0), row('12/01/2023', 'Venda', 'PETR4', 40, 35.0)))
    assert client.post('/api/v1/ledger/trades', json={'ticker': 'PETR4', 'trade_date': '2023-02-01', 'side': 'buy', 'quantity': '10', 'price': '20', 'fees': '1.5'}).status_code == 201
    data = client.get('/api/v1/ledger').json()
    january, february = data['months']
    assert (D(january['bought']), D(january['sold']), D(january['net']), D(january['realized'])) == (3000, 1400, 1600, 200)
    assert D(february['bought']) == D('201.5') and D(data['net']) == D('1801.5') and data['complete'] is True
    assert D(positions(client)['PETR4']['quantity']) == 70


def test_worker_registers_new_tickers_and_renamed_code(client, monkeypatch):
    original = __import__('app.services.fundamentals', fromlist=['identity']).identity

    def identity(ticker, http):
        if ticker == 'ELET3':
            raise ValueError('Ação brasileira ativa não confirmada no cadastro B3')
        return original(ticker, http)
    monkeypatch.setattr('app.services.fundamentals.identity', identity)
    send(client, sheet(row('10/01/2023', 'Compra', 'ELET3', 100, 40.0), row('11/01/2023', 'Compra', 'VALE3', 10, 60.0)))
    assert positions(client) == {} and status(client, 'VALE3')['status'] == 'registering'
    with client.factory() as db:
        assert ledger.register_pending(db, None) is True
        assert ledger.register_pending(db, None) is False
        assert db.scalar(select(func.count()).select_from(Job).where(Job.job_type == 'initial_sync')) == 1
    assert set(positions(client)) == {'VALE3'}
    assert status(client, 'ELET3')['status'] == 'unregistered' and 'não confirmada' in status(client, 'ELET3')['message']
    body = {'ticker': 'ELET3', 'kind': 'rename', 'event_date': '2025-11-10', 'target_ticker': 'AXIA3'}
    assert client.post('/api/v1/ledger/events', json=body).status_code == 201
    with client.factory() as db:
        ledger.register_pending(db, None)
    assert D(positions(client)['AXIA3']['quantity']) == 100 and D(positions(client)['AXIA3']['average_price']) == 40
    assert client.get('/api/v1/ledger').json()['complete'] is True


def test_funds_are_ignored_and_units_accepted(client):
    with client.factory() as db:
        db.add(TickerCatalog(symbol='TAEE11', name='Taesa', sub_type='unit'))
        db.commit()
    result = send(client, sheet(row('10/01/2023', 'Compra', 'TAEE11', 10, 35.0), row('10/01/2023', 'Compra', 'HGLG11', 10, 160.0), row('10/01/2023', 'Compra', 'AAPL34', 10, 40.0))).json()
    assert result['added'] == 1 and sorted(i['ticker'] for i in result['ignored']) == ['AAPL34', 'HGLG11']


def test_selling_everything_closes_the_position_and_undo_reopens_it(client):
    add_position(client, 'PETR4', '10', '30')
    send(client, sheet(row('10/01/2023', 'Compra', 'PETR4', 10, 30.0)))
    sale = send(client, sheet(row('10/03/2023', 'Venda', 'PETR4', 10, 33.0))).json()
    assert positions(client) == {} and status(client, 'PETR4')['status'] == 'closed'
    client.delete(f'/api/v1/ledger/imports/{sale["import_id"]}')
    assert D(positions(client)['PETR4']['quantity']) == 10


def test_ledger_validation_and_auth(client):
    assert client.get('/api/v1/ledger', auth=('admin', 'wrong')).status_code == 401
    assert send(client, b'xx').status_code == 422
    assert client.post('/api/v1/ledger/import', json={'filename': 'a', 'content_base64': '***'}).status_code == 422
    assert client.post('/api/v1/ledger/events', json={'ticker': 'PETR4', 'kind': 'split', 'event_date': '2024-01-01'}).status_code == 422
    future = (date.today() + timedelta(days=3)).isoformat()
    assert client.post('/api/v1/ledger/trades', json={'ticker': 'PETR4', 'trade_date': future, 'side': 'buy', 'quantity': '1', 'price': '1'}).status_code == 422
    send(client, sheet(row('10/01/2023', 'Compra', 'PETR4', 10, 30.0)))
    trade = client.get('/api/v1/ledger/trades').json()['items'][0]
    assert client.delete(f'/api/v1/ledger/trades/{trade["id"]}').status_code == 409


def test_registry_outage_is_retried_and_not_blamed_on_the_ticker(client, monkeypatch):
    import httpx
    calls = []

    def offline(ticker, http):
        calls.append(ticker)
        raise httpx.ReadTimeout('timeout')
    with monkeypatch.context() as patch:
        patch.setattr('app.services.fundamentals.identity', offline)
        send(client, sheet(row('10/01/2023', 'Compra', 'PETR4', 10, 30.0), row('10/01/2023', 'Compra', 'VALE3', 10, 60.0)))
        with client.factory() as db:
            ledger.register_pending(db, None)
    assert len(calls) == 1  # one timeout is enough to stop asking
    assert {t['status'] for t in client.get('/api/v1/ledger').json()['tickers']} == {'registering'}
    with client.factory() as db:
        assert ledger.register_pending(db, None) is False
        job = db.scalar(select(Job).where(Job.job_type == ledger.JOB).order_by(Job.id.desc()).limit(1))
        job.finished_at -= timedelta(minutes=31)
        db.commit()
        assert ledger.register_pending(db, None) is True
    assert set(positions(client)) == {'PETR4', 'VALE3'}
