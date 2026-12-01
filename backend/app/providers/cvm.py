"""CVM open-data downloads, bounded cache and lossless statement parsing."""
import csv
import hashlib
import io
import json
import os
import re
import tempfile
import zipfile
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
import httpx

BASE = 'https://dados.cvm.gov.br/dados/CIA_ABERTA/'
STATEMENTS = {'BPA','BPP','DRE','DVA','DFC_MI','DFC_MD'}

class CVMError(ValueError):
    pass

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))

def download(relative: str, client: httpx.Client):
    root = Path(os.environ.get('CVM_CACHE_DIR', '/tmp/carteira-cvm'))
    root.mkdir(parents=True, exist_ok=True)
    destination = root / relative.rsplit('/', 1)[-1]
    # Refresh at most daily. Files are replaced atomically only after complete downloads.
    if destination.exists() and datetime.fromtimestamp(destination.stat().st_mtime).date() == date.today():
        return destination
    limit = 80 * 1024 * 1024
    with client.stream('GET', BASE + relative) as response:
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise CVMError(f'CVM HTTP {response.status_code}: {relative}')
        fd, filename = tempfile.mkstemp(dir=root)
        try:
            size = 0
            with os.fdopen(fd, 'wb') as output:
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > limit:
                        raise CVMError('Arquivo CVM excedeu o limite de download')
                    output.write(chunk)
            Path(filename).replace(destination)
        finally:
            Path(filename).unlink(missing_ok=True)
    return destination

def registry(client: httpx.Client):
    path = download('CAD/DADOS/cad_cia_aberta.csv', client)
    if path is None:
        raise CVMError('Cadastro CVM não encontrado')
    result = {}
    with path.open(encoding='latin1', newline='') as file:
        for row in csv.DictReader(file, delimiter=';'):
            if row['SIT'] == 'ATIVO' and row.get('TP_MERC') == 'BOLSA':
                result[str(int(row['CD_CVM']))] = {'cnpj':re.sub(r'\D','',row['CNPJ_CIA']), 'name':row['DENOM_SOCIAL'], 'sector':row['SETOR_ATIV'],'category':row.get('CATEG_REG','')}
    return result

def parse_archive(path: Path, kind: str, year: int, target_codes: set[str], *, scope_filter=None, periods=None, current_only=False):
    """Return all versions/scopes and fiscal orders for targeted companies only."""
    groups = defaultdict(dict)
    disclosed = {}
    with zipfile.ZipFile(path) as archive:
        meta_name = f'{kind.lower()}_cia_aberta_{year}.csv'
        if meta_name in archive.namelist():
            with io.TextIOWrapper(archive.open(meta_name), encoding='latin1', newline='') as file:
                for row in csv.DictReader(file, delimiter=';'):
                    code = str(int(row['CD_CVM']))
                    if code in target_codes:
                        key = (code, row['DT_REFER'], int(row['VERSAO']))
                        received = row.get('DT_RECEB')
                        if received:
                            disclosed[key] = datetime.fromisoformat(received).replace(tzinfo=ZoneInfo('America/Sao_Paulo'))
        pattern = re.compile(rf'{kind.lower()}_cia_aberta_(BPA|BPP|DRE|DVA|DFC_MI|DFC_MD)_(con|ind)_{year}\.csv')
        for info in archive.infolist():
            match = pattern.fullmatch(info.filename)
            if not match:
                continue
            if info.file_size > 400 * 1024 * 1024:
                raise CVMError('Demonstração CVM excedeu o limite de leitura')
            statement, scope = match.groups()
            if scope_filter is not None and scope!=scope_filter:continue
            with io.TextIOWrapper(archive.open(info), encoding='latin1', newline='') as file:
                for row in csv.DictReader(file, delimiter=';'):
                    code = str(int(row['CD_CVM']))
                    if code not in target_codes:
                        continue
                    if periods is not None and date.fromisoformat(row['DT_REFER']) not in periods:continue
                    if current_only and row['ORDEM_EXERC'].upper() not in {'ÚLTIMO','ULTIMO'}:continue
                    if row.get('MOEDA') != 'REAL' or row.get('ESCALA_MOEDA') not in {'MIL','UNIDADE'}:
                        raise CVMError(f'Escala/moeda não suportada: CVM {code}')
                    amount = Decimal(row['VL_CONTA']) * (1000 if row['ESCALA_MOEDA'] == 'MIL' else 1)
                    if not amount.is_finite():
                        raise CVMError('Fato financeiro não finito')
                    end = date.fromisoformat(row['DT_FIM_EXERC'])
                    start = date.fromisoformat(row.get('DT_INI_EXERC') or row['DT_FIM_EXERC'])
                    fiscal_order = row['ORDEM_EXERC']
                    key = (code, row['DT_REFER'], int(row['VERSAO']), scope)
                    fact_key = (statement, row['CD_CONTA'], start.isoformat(), end.isoformat(), fiscal_order)
                    fact = {'statement':statement,'account_code':row['CD_CONTA'],'description':row['DS_CONTA'], 'amount':str(amount),'period_start':start.isoformat(),'period_end':end.isoformat(),'period_type':'stock' if statement in {'BPA','BPP'} else 'flow','fiscal_order':fiscal_order,'raw_json':canonical(row)}
                    previous = groups[key].get(fact_key)
                    if previous and previous != fact:
                        raise CVMError('Linhas contábeis conflitantes no mesmo relatório')
                    groups[key][fact_key] = fact
    for (code, period, version, scope), facts_by_key in sorted(groups.items()):
        facts = [facts_by_key[k] for k in sorted(facts_by_key)]
        yield {'cvm_code':code,'period_end':date.fromisoformat(period),'type':kind,'version':version,'scope':scope,
               'source_url':BASE+f'DOC/{kind}/DADOS/{kind.lower()}_cia_aberta_{year}.zip',
               'content_hash':hashlib.sha256(canonical(facts).encode()).hexdigest(),
               'disclosed_at':disclosed.get((code,period,version)),'facts':facts}

def parse_capital(path,kind,year,target_codes):
    with zipfile.ZipFile(path) as archive:
        name=f'{kind.lower()}_cia_aberta_composicao_capital_{year}.csv'
        meta=f'{kind.lower()}_cia_aberta_{year}.csv'
        if name not in archive.namelist() or meta not in archive.namelist():return
        mapping={}
        with io.TextIOWrapper(archive.open(meta),encoding='latin1') as file:
            for row in csv.DictReader(file,delimiter=';'):
                code=str(int(row['CD_CVM']))
                if code in target_codes:mapping[row['CNPJ_CIA']]=code
        with io.TextIOWrapper(archive.open(name),encoding='latin1') as file:
            for row in csv.DictReader(file,delimiter=';'):
                code=mapping.get(row['CNPJ_CIA'])
                if code is None:continue
                fields={'common_issued':'QT_ACAO_ORDIN_CAP_INTEGR','preferred_issued':'QT_ACAO_PREF_CAP_INTEGR','common_treasury':'QT_ACAO_ORDIN_TESOURO','preferred_treasury':'QT_ACAO_PREF_TESOURO'}
                if any(row.get(column) in {None,''} for column in fields.values()):continue
                values={key:Decimal(row[column]) for key,column in fields.items()}
                if any(not v.is_finite() or v<0 or v!=v.to_integral_value() for v in values.values()):raise CVMError('Composição do capital não inteira ou negativa')
                if values['common_treasury']>values['common_issued'] or values['preferred_treasury']>values['preferred_issued']:raise CVMError('Ações em tesouraria excedem capital integralizado')
                encoded=canonical(row)
                yield {'cvm_code':code,'period_end':date.fromisoformat(row['DT_REFER']),'type':kind,'version':int(row['VERSAO']),**values,'source_url':BASE+f'DOC/{kind}/DADOS/{kind.lower()}_cia_aberta_{year}.zip','content_hash':hashlib.sha256(encoded.encode()).hexdigest(),'raw_json':encoded}
