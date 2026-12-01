import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / 'backend'))
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import httpx
import pytest
from app.providers.brapi import quote, ProviderError

def payload():
    day = datetime.now(timezone.utc) - timedelta(days=7)
    while day.weekday() > 4:
        day -= timedelta(days=1)
    return {'results':[{'requestedSymbol':'PETR4','symbol':'PETR4','changed':False,'data':{'currency':'BRL','regularMarketPrice':'41.83','regularMarketTime':day.replace(hour=22).isoformat()}}]}

def test_quote_decimal_and_date():
    response=payload()
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=response))) as client:
        date, close = quote('PETR4',client)
    assert close == Decimal('41.83')
    assert date.isoformat() == response['results'][0]['data']['regularMarketTime'][:10]

@pytest.mark.parametrize('failure',['rename','missing','intraday','currency','invalid'])
def test_reject_ambiguous_quotes(failure):
    response=payload()
    result=response['results'][0]
    if failure=='rename': result['changed']=True
    if failure=='missing': response['results']=[]
    if failure=='intraday': result['data']['regularMarketTime']=result['data']['regularMarketTime'].replace('T22:','T14:')
    if failure=='currency': result['data']['currency']='USD'
    if failure=='invalid': result['data']['regularMarketPrice']='NaN'
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=response))) as client:
        with pytest.raises(ProviderError): quote('PETR4',client)
