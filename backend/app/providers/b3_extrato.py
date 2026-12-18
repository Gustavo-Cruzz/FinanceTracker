"""Reader for the "Negociação" spreadsheet exported from B3's investor area.

Nothing is guessed: an unreadable row rejects the whole file, and rows that are
not cash-market trades are returned separately so the user can see them.
"""
import io
import re
import unicodedata
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MAX_BYTES = 2 * 1024 * 1024
MAX_UNPACKED = 40 * 1024 * 1024
MAX_ROWS = 50000
COLUMNS = {
    'date': ['data do negocio'],
    'side': ['tipo de movimentacao'],
    'market': ['mercado'],
    'institution': ['instituicao'],
    'ticker': ['codigo de negociacao'],
    'quantity': ['quantidade'],
    'price': ['preco'],
    'value': ['valor'],
}


class ExtratoError(ValueError):
    pass


def plain(value):
    text = unicodedata.normalize('NFKD', str(value if value is not None else ''))
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).lower().split())


def number(value):
    """Numeric cells or Brazilian/plain text. "1.234" is ambiguous in text, so it is rejected."""
    if isinstance(value, bool) or value is None:
        raise ValueError('número ausente')
    if isinstance(value, (int, float)):
        result = Decimal(str(value))
    else:
        text = re.sub(r'[R$\s\u00a0]', '', str(value))
        if ',' in text:
            if not re.fullmatch(r'(\d{1,3}(\.\d{3})+|\d+),\d+', text):
                raise ValueError(f'número inválido: {value}')
            text = text.replace('.', '').replace(',', '.')
        elif re.fullmatch(r'\d{1,3}(\.\d{3})+', text):
            raise ValueError(f'número ambíguo: {value}')
        try:
            result = Decimal(text)
        except InvalidOperation:
            raise ValueError(f'número inválido: {value}')
    if not result.is_finite():
        raise ValueError('número inválido')
    return result


def day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value).strip(), '%d/%m/%Y').date()


def open_workbook(content):
    from openpyxl import load_workbook
    if len(content) > MAX_BYTES:
        raise ExtratoError('Arquivo maior que 2 MB. Exporte um período menor.')
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED:
                raise ExtratoError('Planilha grande demais. Exporte um período menor.')
        return load_workbook(io.BytesIO(content), data_only=True)
    except ExtratoError:
        raise
    except Exception:
        raise ExtratoError('O arquivo não é uma planilha .xlsx válida.')


def find_header(sheet):
    seen = set()
    for index, row in enumerate(sheet.iter_rows(min_row=1, max_row=15, values_only=True), 1):
        names = [plain(cell) for cell in row]
        seen.update(names)
        found = {key: next((names.index(alias) for alias in aliases if alias in names), None) for key, aliases in COLUMNS.items()}
        if all(position is not None for position in found.values()):
            return index, found, seen
    return None, None, seen


def parse(content):
    """Returns (trades, ignored) from the spreadsheet bytes."""
    seen = set()
    for sheet in open_workbook(content).worksheets:
        index, columns, names = find_header(sheet)
        seen |= names
        if index:
            break
    else:
        if 'entrada/saida' in seen:
            raise ExtratoError('Este é o extrato de Movimentação. Exporte o relatório "Negociação" na Área do Investidor da B3.')
        raise ExtratoError('Colunas do extrato de Negociação da B3 não encontradas. Exporte o relatório "Negociação" em Excel.')
    if sheet.max_row > MAX_ROWS:
        raise ExtratoError('Extrato com linhas demais. Exporte um período menor.')
    trades, ignored = [], []
    for line, row in enumerate(sheet.iter_rows(min_row=index + 1, values_only=True), index + 1):
        cell = {key: row[position] if position < len(row) else None for key, position in columns.items()}
        # Blank lines and a trailing totals line carry neither a date nor a ticker.
        if not cell['date'] and not cell['ticker']:
            continue
        ticker = str(cell['ticker'] or '').strip().upper()
        market = plain(cell['market'])
        try:
            when = day(cell['date'])
            if 'vista' not in market and 'fracionari' not in market:
                ignored.append({'line': line, 'ticker': ticker, 'date': when, 'reason': f'Mercado não suportado: {cell["market"]}'})
                continue
            side = {'compra': 'buy', 'venda': 'sell'}.get(plain(cell['side']))
            if side is None:
                raise ValueError(f'tipo de movimentação desconhecido: {cell["side"]}')
            # Fractional-market codes (PETR4F) are the same share as the round lot.
            ticker = re.sub(r'^([A-Z][A-Z0-9]{3}\d{1,2})F$', r'\1', ticker)
            if not ticker:
                raise ValueError('código de negociação ausente')
            quantity, price, value = number(cell['quantity']), number(cell['price']), number(cell['value'])
            if quantity <= 0 or price < 0:
                raise ValueError('quantidade ou preço inválido')
            if when > date.today():
                raise ValueError('data no futuro')
            if abs(quantity * price - value) > max(Decimal('0.05'), value * Decimal('0.01')):
                raise ValueError('quantidade × preço não confere com o valor')
        except ValueError as exc:
            raise ExtratoError(f'Linha {line}: {exc}. Nada foi importado.')
        trades.append({'line': line, 'ticker': ticker, 'trade_date': when, 'side': side, 'quantity': quantity, 'price': price, 'institution': ' '.join(str(cell['institution'] or '').split())[:200]})
    if not trades and not ignored:
        raise ExtratoError('O extrato não tem operações.')
    return trades, ignored
