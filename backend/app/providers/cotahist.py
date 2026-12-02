"""Official unadjusted B3 daily closing files, public 245-byte layout revision 02."""
import hashlib
import os
import tempfile
import zipfile
from datetime import date,timedelta
from decimal import Decimal
from pathlib import Path
from app.providers.b3 import equity_isin

BASE='https://bvmf.bmfbovespa.com.br/InstDados/SerHist/'
SOURCE='b3-cotahist'

class CotahistError(ValueError):pass

def download(client,day):
    name='COTAHIST_D'+day.strftime('%d%m%Y')+'.ZIP'
    root=Path(os.environ.get('CVM_CACHE_DIR','/tmp/carteira-cvm'))/'prices'
    root.mkdir(parents=True,exist_ok=True)
    path=root/name
    if path.exists():return path
    with client.stream('GET',BASE+name) as response:
        if response.status_code==404:return None
        if response.status_code!=200:raise CotahistError(f'COTAHIST B3 HTTP {response.status_code}')
        fd,temporary=tempfile.mkstemp(dir=root)
        try:
            size=0
            with os.fdopen(fd,'wb') as file:
                for chunk in response.iter_bytes():
                    size+=len(chunk)
                    if size>20*1024*1024:raise CotahistError('Arquivo diário COTAHIST excedeu 20 MB')
                    file.write(chunk)
            if not zipfile.is_zipfile(temporary):raise CotahistError('B3 não retornou um ZIP; fonte indisponível')
            Path(temporary).replace(path)
        finally:Path(temporary).unlink(missing_ok=True)
    return path

def parse(path,day,expected):
    result={}
    with zipfile.ZipFile(path) as archive:
        names=[n for n in archive.namelist() if n.upper().endswith('.TXT')]
        if len(names)!=1 or archive.getinfo(names[0]).file_size>150*1024*1024:raise CotahistError('Estrutura COTAHIST inválida')
        with archive.open(names[0]) as file:
            header=False;trailer=False;count=0
            for raw in file:
                line=raw.rstrip(b'\r\n');count+=1
                if len(line)!=245:raise CotahistError('Registro COTAHIST fora do layout de 245 bytes')
                text=line.decode('latin1')
                if text[:2]=='00':
                    if count!=1 or 'COTAHIST' not in text:raise CotahistError('Cabeçalho COTAHIST inválido')
                    header=True;continue
                if text[:2]=='99':
                    # Daily files count quote records, excluding 00/99 (verified against the distributed ZIP).
                    if int(text[31:42])!=count-2:raise CotahistError('Quantidade de registros do COTAHIST diverge do trailer')
                    trailer=True;continue
                if not header or trailer or text[:2]!='01':raise CotahistError('Ordem de registros COTAHIST inválida')
                ticker=text[12:24].strip()
                if ticker not in expected or text[24:27]!='010' or text[10:12]!='02':continue
                if text[2:10]!=day.strftime('%Y%m%d') or text[52:56].strip()!='R$':raise CotahistError('Data/moeda da ação diverge no COTAHIST')
                isin=text[230:242].strip()
                if isin!=expected[ticker] or not equity_isin(ticker,isin):raise CotahistError(f'ISIN de {ticker} mudou; revisão de identidade necessária')
                factor=int(text[210:217])
                if factor<=0:raise CotahistError('Fator de cotação inválido')
                close=Decimal(text[108:121])/100/Decimal(factor)
                if close<=0:raise CotahistError('Fechamento inválido')
                entry={'ticker':ticker,'isin':isin,'price_date':day,'close':close,'source':SOURCE,'source_url':BASE+path.name,'raw_line':text,'quotation_factor':factor}
                if ticker in result:raise CotahistError('Mais de um registro à vista para o mesmo ticker')
                result[ticker]=entry
            if not header or not trailer:raise CotahistError('Arquivo COTAHIST incompleto')
    return result

def latest(client,asof,expected):
    """Up to ten calendar days cover weekends/ordinary holiday closures; never invent a trade date."""
    for offset in range(10):
        day=asof-timedelta(days=offset)
        if day.weekday()>4:continue
        path=download(client,day)
        if path is None:continue
        return parse(path,day,expected)
    raise CotahistError('Nenhum arquivo de pregão da B3 disponível nos últimos dez dias')
