"""Daily quotes. Never silently substitute a renamed or converted security."""
import os
from dataclasses import dataclass
from datetime import date
import json
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import httpx

class ProviderError(ValueError):
    pass

@dataclass(frozen=True)
class Quote:
    price_date: date
    close: Decimal
    market_cap: Decimal | None
    raw_json: str

    def __iter__(self):
        yield self.price_date
        yield self.close

def quote(ticker: str, client: httpx.Client, *, allow_intraday_cap=False):
    token = os.environ.get('BRAPI_TOKEN', '')
    response = client.get('https://brapi.dev/api/v2/stocks/quote', params={'symbols': ticker}, headers={'Authorization': f'Bearer {token}'} if token else {})
    if response.status_code != 200:
        raise ProviderError(f'brapi HTTP {response.status_code}: confira token, cobertura e limite do plano gratuito')
    results = response.json().get('results', [])
    result = next((r for r in results if r.get('requestedSymbol') == ticker), None)
    if not result or result.get('changed') or result.get('symbol') != ticker:
        raise ProviderError('Ativo ausente ou ticker convertido: exige revisão manual')
    data = result['data']
    if data.get('currency') != 'BRL':
        raise ProviderError('Moeda diferente de BRL')
    close = Decimal(str(data.get('regularMarketPrice')))
    if not close.is_finite() or close <= 0:
        raise ProviderError('Cotação inválida')
    timestamp = datetime.fromisoformat(data['regularMarketTime'].replace('Z', '+00:00'))
    if timestamp.tzinfo is None or timestamp > datetime.now(timezone.utc):
        raise ProviderError('Data de cotação inválida')
    local = timestamp.astimezone(ZoneInfo('America/Sao_Paulo'))
    # Only store quotes labelled after the closing session. Do not turn intraday prices into closes.
    if not allow_intraday_cap and (local.weekday() > 4 or local.hour < 18):
        raise ProviderError('Fornecedor não confirmou cotação após fechamento; preço não gravado')
    cap = Decimal(str(data['marketCap'])) if data.get('marketCap') is not None else None
    if cap is not None and (not cap.is_finite() or cap<=0):
        cap=None
    return Quote(local.date(),close,cap,json.dumps(result,sort_keys=True,ensure_ascii=False))
