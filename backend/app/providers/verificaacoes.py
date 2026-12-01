"""Conservative parser for publicly accessible VerificaAções quote pages."""
import hashlib
import re
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import quote
from sqlalchemy import select
from app.models import ExternalFundamentalSnapshot,now
from app.providers.cvm import canonical

BASE='https://www.verificaacoes.com.br/Acao/'
class SourceError(ValueError):pass

class TextParser(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in {'script','style','noscript'}:self.hidden+=1
        if tag in {'p','div','h1','h2','h3','h4','section','br','td','th','li'}:self.parts.append('\n')
    def handle_endtag(self,tag):
        if tag in {'script','style','noscript'} and self.hidden:self.hidden-=1
        if tag in {'p','div','h1','h2','h3','h4','section','td','th','li'}:self.parts.append('\n')
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data+' ')

def parse_page(html,ticker):
    parser=TextParser();parser.feed(html)
    text=' '.join(''.join(parser.parts).split())
    if not re.search(r'\b'+re.escape(ticker)+r'\b',text,re.I):raise SourceError('Página não identifica o ativo solicitado')
    # Restrict extraction to the executive summary, where each label precedes its number.
    match=re.search(r'Resumo Executivo(.{0,2500}?)Indicadores Fundamentalistas',text,re.I)
    if not match:raise SourceError('Resumo de indicadores não encontrado; estrutura da página pode ter mudado')
    summary=match.group(1)
    def amount(label):
        pattern=label+r'\s*R\$\s*([\d.]+,\d{2,8})(?!\d)'
        hits=re.findall(pattern,summary,re.I)
        if len(hits)!=1:return None
        try:value=Decimal(hits[0].replace('.','').replace(',','.'))
        except InvalidOperation:return None
        return str(value) if value.is_finite() and value>0 else None
    values={'graham':amount(r'Preço\s+Justo\s+Graham'),'bazin':amount(r'Preço\s+Teto\s+Bazin'),'price':amount(r'Preço\s+Atual')}
    if values['graham'] is None and values['bazin'] is None:raise SourceError('Nenhum preço Graham ou Bazin verificável na página')
    for key,pattern in [('fundamental_date',r'Fundamentos atualizados em:\s*(\d{2}/\d{2}/\d{4})'),('price_date',r'Cotação atualizada em:\s*(\d{2}/\d{2}/\d{4})')]:
        found=re.search(pattern,text,re.I);values[key]=found.group(1) if found else None
    return values

def sync_asset(db,client,asset):
    url=BASE+quote(asset.ticker,safe='')
    with client.stream('GET',url,headers={'Accept':'text/html'},follow_redirects=False) as response:
        if response.status_code!=200:raise SourceError(f'VerificaAções HTTP {response.status_code}; consulta indisponível')
        if 'text/html' not in response.headers.get('content-type','').lower():raise SourceError('Resposta não é HTML')
        chunks=[];size=0
        for chunk in response.iter_bytes():
            size+=len(chunk)
            if size>2_000_000:raise SourceError('Página excede o limite de tamanho')
            chunks.append(chunk)
    values=parse_page(b''.join(chunks).decode('utf-8',errors='replace'),asset.ticker)
    encoded=canonical(values);fingerprint=hashlib.sha256(encoded.encode()).hexdigest()
    existing=db.scalar(select(ExternalFundamentalSnapshot).where(ExternalFundamentalSnapshot.asset_id==asset.id,ExternalFundamentalSnapshot.content_hash==fingerprint))
    if not existing:db.add(ExternalFundamentalSnapshot(asset_id=asset.id,source_url=url,content_hash=fingerprint,data_json=encoded))
    else:existing.observed_at=now()
    db.commit()
