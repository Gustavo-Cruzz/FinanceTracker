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


# ---------------------------------------------------------------------------
# Plan-aware client. The free plan (1,000 requests/month, 1 symbol per request,
# 30-minute delay, 3 months of daily history) is the baseline; switching to a
# paid plan only requires BRAPI_PLAN=startup|pro|business in the environment.
# ---------------------------------------------------------------------------
import calendar
from datetime import timedelta

BASE='https://brapi.dev/api'

PLANS={
    'free':{'label':'Gratuito','monthly':1000,'per_request':1,'history_range':'3mo','dividends':False,'refresh_minutes':30},
    'startup':{'label':'Startup','monthly':150000,'per_request':10,'history_range':'1y','dividends':True,'refresh_minutes':15},
    'pro':{'label':'Pro','monthly':500000,'per_request':20,'history_range':'10y','dividends':True,'refresh_minutes':5},
    'business':{'label':'Business','monthly':10000000,'per_request':100,'history_range':'10y','dividends':True,'refresh_minutes':5},
}
# Part of the monthly quota is never spent automatically: it stays available
# for manual refreshes and new positions.
RESERVE=0.10

class QuotaExceeded(ProviderError):
    pass

class PlanRestriction(ProviderError):
    pass

def plan_name():
    name=os.environ.get('BRAPI_PLAN','free').strip().lower()
    return name if name in PLANS else 'free'

def plan():
    return PLANS[plan_name()]

def token():
    return os.environ.get('BRAPI_TOKEN','').strip()

def month_key(moment=None):
    moment=moment or datetime.now(ZoneInfo('America/Sao_Paulo'))
    return moment.strftime('%Y-%m')

def usage_record(db,period=None):
    from sqlalchemy import select
    from app.models import ProviderUsage
    period=period or month_key()
    record=db.scalar(select(ProviderUsage).where(ProviderUsage.provider=='brapi',ProviderUsage.period==period))
    if record is None:
        record=ProviderUsage(provider='brapi',period=period,requests=0,blocked_features_json='[]')
        db.add(record);db.flush()
    return record

def blocked_features(db):
    return set(json.loads(usage_record(db).blocked_features_json or '[]'))

def report_is_fresh(record,moment):
    """The quota renews on the billing date, so an old balance must not block calls until month end."""
    updated=record.updated_at
    if updated is None:return True
    if updated.tzinfo is None:updated=updated.replace(tzinfo=timezone.utc)
    return moment-updated<timedelta(hours=24)

def budget(db,moment=None):
    """Requests still available this month and a fair daily share of them."""
    moment=moment or datetime.now(ZoneInfo('America/Sao_Paulo'))
    record=usage_record(db,month_key(moment))
    limit=plan()['monthly']
    used=record.requests
    remaining=limit-used
    if record.remaining_reported is not None and report_is_fresh(record,moment):remaining=min(remaining,record.remaining_reported)
    spendable=max(0,remaining-int(limit*RESERVE))
    days_left=calendar.monthrange(moment.year,moment.month)[1]-moment.day+1
    return {'limit':limit,'used':used,'remaining':max(0,remaining),'spendable':spendable,'daily':spendable//max(1,days_left),'period':record.period}

class Brapi:
    def __init__(self,db,client,*,manual=False):
        self.db=db;self.client=client;self.manual=manual

    def get(self,path,params,*,feature,authenticated=True):
        if authenticated and not token():
            raise ProviderError('BRAPI_TOKEN não configurado')
        record=usage_record(self.db)
        if feature in set(json.loads(record.blocked_features_json or '[]')):
            raise PlanRestriction(f'Recurso "{feature}" não incluído no plano brapi atual')
        if authenticated:
            info=budget(self.db)
            # Manual actions may use the reserve, automatic ones may not.
            if (info['remaining'] if self.manual else info['spendable'])<=0:
                raise QuotaExceeded('Cota mensal da brapi reservada ou esgotada; aguarde o próximo mês ou troque de plano')
        headers={'Authorization':f'Bearer {token()}'} if authenticated else {}
        response=self.client.get(BASE+path,params=params,headers=headers,timeout=30)
        if authenticated:
            record.requests+=1
            remaining=response.headers.get('RateLimit-Remaining','')
            window=response.headers.get('RateLimit-Limit','')
            # Some symbols (PETR4) answer with a 20-per-minute window in the same headers;
            # only a window as large as the plan's quota describes the monthly balance.
            if remaining.isdigit() and window.isdigit() and int(window)>=plan()['monthly']:
                record.remaining_reported=int(remaining)
                record.updated_at=datetime.now(timezone.utc)
        record.last_status=response.status_code
        if response.status_code==403:
            blocked=set(json.loads(record.blocked_features_json or '[]'))|{feature}
            record.blocked_features_json=json.dumps(sorted(blocked))
            record.last_error=f'{feature}: não incluído no plano'
            self.db.commit()
            raise PlanRestriction(f'Recurso "{feature}" não incluído no plano brapi atual')
        if response.status_code==429:
            record.last_error='Limite da brapi atingido (HTTP 429)'
            self.db.commit()
            raise QuotaExceeded('Limite da brapi atingido; nova tentativa mais tarde')
        if response.status_code==401:
            record.last_error='Token brapi inválido (HTTP 401)'
            self.db.commit()
            raise ProviderError('Token brapi inválido ou expirado (HTTP 401)')
        if response.status_code!=200:
            record.last_error=f'{feature}: HTTP {response.status_code}'
            self.db.commit()
            raise ProviderError(f'brapi HTTP {response.status_code} em {feature}')
        record.last_error=None
        self.db.commit()
        return response.json()

    def quotes(self,tickers):
        """Delayed quotes keyed by ticker. Renamed or non-BRL securities are skipped."""
        result={};errors={}
        size=plan()['per_request']
        for start in range(0,len(tickers),size):
            batch=tickers[start:start+size]
            try:
                payload=self.get('/v2/stocks/quote',{'symbols':','.join(batch)},feature='quote')
            except (QuotaExceeded,PlanRestriction):
                raise
            except ProviderError as exc:
                for ticker in batch:errors[ticker]=str(exc)
                continue
            for item in payload.get('results',[]):
                ticker=item.get('requestedSymbol')
                if ticker not in batch:continue
                try:result[ticker]=parse_quote(item)
                except ProviderError as exc:errors[ticker]=str(exc)
            for ticker in batch:
                if ticker not in result and ticker not in errors:errors[ticker]='Ativo sem cotação na brapi'
        return result,errors

    def history(self,ticker,range_=None):
        payload=self.get('/v2/stocks/historical',{'symbols':ticker,'range':range_ or plan()['history_range'],'interval':'1d','sortOrder':'asc'},feature='history')
        rows=[]
        for item in payload.get('results',[]):
            if item.get('requestedSymbol',item.get('symbol'))!=ticker or item.get('changed'):continue
            for point in item.get('data',{}).get('historicalDataPrice',[]) or []:
                parsed=parse_point(point)
                if parsed:rows.append(parsed)
        return rows

    def dividends(self,ticker,start=None):
        params={'symbols':ticker,'sortOrder':'desc'}
        if start:params['startDate']=start.isoformat()
        payload=self.get('/v2/stocks/dividends',params,feature='dividends')
        rows=[]
        for item in payload.get('results',[]):
            if item.get('requestedSymbol',item.get('symbol'))!=ticker or item.get('changed'):continue
            for entry in item.get('data',{}).get('cashDividends',[]) or []:
                parsed=parse_dividend(entry)
                if parsed:rows.append(parsed)
        return rows

    def catalog(self):
        """Ticker catalog for search; public endpoint, sent without the token so it costs no quota."""
        rows=[];page=1
        while page<=5:
            payload=self.get('/v2/tickers',{'type':'stock','limit':2000,'page':page,'sortBy':'symbol','sortOrder':'asc'},feature='tickers',authenticated=False)
            for item in payload.get('results',[]):
                symbol=str(item.get('symbol') or '').upper()
                if item.get('isActive') is False or not symbol:continue
                rows.append({'symbol':symbol,'name':item.get('longName') or item.get('name') or symbol,'sub_type':item.get('subType'),'sector':item.get('sector'),'logo_url':item.get('logoUrl')})
            if not payload.get('pagination',{}).get('hasNextPage'):break
            page+=1
        return rows

def decimal_or_none(value):
    if value is None or value=='':return None
    try:number=Decimal(str(value))
    except Exception:return None
    return number if number.is_finite() else None

def parse_quote(item):
    if item.get('changed') or item.get('symbol')!=item.get('requestedSymbol'):
        raise ProviderError('Ticker convertido pela brapi: exige revisão manual')
    data=item.get('data') or {}
    if data.get('currency')!='BRL':raise ProviderError('Moeda diferente de BRL')
    price=decimal_or_none(data.get('regularMarketPrice'))
    if price is None or price<=0:raise ProviderError('Cotação inválida')
    try:moment=datetime.fromisoformat(str(data['regularMarketTime']).replace('Z','+00:00'))
    except Exception:raise ProviderError('Horário da cotação inválido')
    if moment.tzinfo is None:moment=moment.replace(tzinfo=timezone.utc)
    if moment>datetime.now(timezone.utc)+timedelta(minutes=5):raise ProviderError('Horário da cotação no futuro')
    cap=decimal_or_none(data.get('marketCap'))
    positive=lambda v:v if v is not None and v>0 else None
    return {'price':price,'change':decimal_or_none(data.get('regularMarketChange')),'change_percent':decimal_or_none(data.get('regularMarketChangePercent')),'previous_close':positive(decimal_or_none(data.get('regularMarketPreviousClose'))),'day_high':positive(decimal_or_none(data.get('regularMarketDayHigh'))),'day_low':positive(decimal_or_none(data.get('regularMarketDayLow'))),'week52_high':positive(decimal_or_none(data.get('fiftyTwoWeekHigh'))),'week52_low':positive(decimal_or_none(data.get('fiftyTwoWeekLow'))),'volume':positive(decimal_or_none(data.get('regularMarketVolume'))),'market_cap':positive(cap),'quote_time':moment,'short_name':data.get('shortName') or data.get('longName'),'logo_url':data.get('logourl') or data.get('logoUrl'),'raw_json':json.dumps(item,sort_keys=True,ensure_ascii=False,default=str)}

def parse_point(point):
    close=decimal_or_none(point.get('close'))
    if close is None or close<=0:return None
    raw=point.get('date')
    try:
        if isinstance(raw,(int,float)):day=datetime.fromtimestamp(raw,ZoneInfo('America/Sao_Paulo')).date()
        else:day=datetime.fromisoformat(str(raw).replace('Z','+00:00')).astimezone(ZoneInfo('America/Sao_Paulo')).date()
    except Exception:
        return None
    adjusted=decimal_or_none(point.get('adjustedClose'))
    return {'date':day,'close':close,'adjusted_close':adjusted if adjusted is not None and adjusted>0 else None}

def parse_day(value):
    if not value:return None
    try:return datetime.fromisoformat(str(value).replace('Z','+00:00')).date()
    except ValueError:return None

def parse_dividend(entry):
    rate=decimal_or_none(entry.get('rate'))
    if rate is None or rate<=0:return None
    return {'label':str(entry.get('label') or 'PROVENTO')[:40],'rate':rate,'ex_date':parse_day(entry.get('exDate') or entry.get('lastDatePrior')),'payment_date':parse_day(entry.get('paymentDate')),'approved_on':parse_day(entry.get('approvedOn')),'related_to':entry.get('relatedTo')}
