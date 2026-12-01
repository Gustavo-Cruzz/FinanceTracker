"""Public IF.data files used by BCB's own web interface (2025+ taxonomy).
No execution of JavaScript formulas received from the service.
"""
import calendar
import hashlib
import json
import os
import tempfile
from datetime import date,datetime
from decimal import Decimal
from pathlib import Path
from app.providers.cvm import canonical
from app.services.indicators import normalized

BASE='https://www3.bcb.gov.br/ifdata/rest/'

class IFDataError(ValueError):pass

def document(client,endpoint,parameters=None):
    key=hashlib.sha256(canonical([endpoint,parameters]).encode()).hexdigest()
    root=Path(os.environ.get('CVM_CACHE_DIR','/tmp/carteira-cvm'))/'bcb'
    root.mkdir(parents=True,exist_ok=True)
    path=root/(key+'.json')
    if path.exists() and datetime.fromtimestamp(path.stat().st_mtime).date()==date.today():
        text=path.read_text()
    else:
        response=client.get(BASE+endpoint,params=parameters)
        if response.status_code!=200 or len(response.content)>40*1024*1024:
            raise IFDataError(f'IF.data indisponível ou resposta excessiva (HTTP {response.status_code})')
        text=response.text
        data=json.loads(text,parse_float=Decimal)
        if not isinstance(data,(list,dict)) or (isinstance(data,dict) and 'errormsg' in data):
            raise IFDataError('Formato do IF.data não reconhecido')
        fd,temporary=tempfile.mkstemp(dir=root)
        try:
            with os.fdopen(fd,'w') as file:file.write(text)
            Path(temporary).replace(path)
        finally:Path(temporary).unlink(missing_ok=True)
    return json.loads(text,parse_float=Decimal)

def period_data(client,period):
    files=period['files'];month=period['dt']
    def file(label):
        matches=[f['f'] for f in files if f'/{label}{month}' in f['f']]
        if len(matches)!=1:raise IFDataError('Arquivos IF.data ambíguos/ausentes: '+label)
        return document(client,'arquivos',{'nomeArquivo':matches[0]}),matches[0]
    def exact_file(name):
        matches=[f['f'] for f in files if f['f'].endswith('/'+name)]
        if len(matches)!=1:raise IFDataError('Arquivo IF.data não encontrado: '+name)
        return document(client,'arquivos',{'nomeArquivo':matches[0]}),matches[0]
    individual,individual_file=exact_file(f'cadastro{month}_1006.json')
    prudential,prudential_file=exact_file(f'cadastro{month}_1009.json')
    infos,info_file=exact_file(f'info{month}.json')
    info_by_id={r['id']:r for r in infos}
    # Verify identities of the source columns instead of inferring from numeric IDs alone.
    required={79664:('basileia',79664),79874:('inadimplencia',148834),79868:('c1',148835),79869:('c2',148836),79870:('c3',148837),79871:('c4',148838),79872:('c5',148839),79876:('nao informada',149385)}
    for id,(name,lid) in required.items():
        field=info_by_id.get(id,{})
        if name not in normalized(field.get('n','')) or field.get('lid')!=lid:
            raise IFDataError('Taxonomia IF.data mudou; revisar coluna '+str(id))
    values={};source_files=[]
    for area in sorted({info_by_id[id]['a'] for id in required}):
        data,source=exact_file(f'dados{month}_{area}.json')
        source_files.append(source)
        for entry in data['values']:
            key=str(entry['e'])
            for value in entry['v']:
                values.setdefault(key,{})[value['i']]=value['v']
    return individual,prudential,values,{'individual_file':individual_file,'prudential_file':prudential_file,'info_file':info_file,'value_files':source_files,'column_metadata':{str(id):info_by_id[id] for id in required}}

def observations(client,companies,today=None):
    today=today or date.today()
    catalog=document(client,'relatorios2025a2030')
    periods=[r for r in catalog if today.year-2<=int(r['dt'])//100<=today.year and date(int(r['dt'])//100,int(r['dt'])%100,calendar.monthrange(int(r['dt'])//100,int(r['dt'])%100)[1])<=today]
    for period in sorted(periods,key=lambda r:r['dt']):
        individual,prudential,values,provenance=period_data(client,period)
        for company in companies:
            root=(company.cnpj or '')[:8]
            candidates=[r for r in individual if str(r.get('c0','')).zfill(8)==root]
            if len(candidates)!=1:continue
            individual_row=candidates[0]
            prudential_code=individual_row.get('c15')
            groups=[r for r in prudential if (prudential_code and r.get('c15')==prudential_code) or (not prudential_code and str(r.get('c0','')).zfill(8)==root)]
            if len(groups)!=1:continue
            group=groups[0]
            record=values.get(str(group['c0']),{})
            def number(id):
                raw=record.get(id)
                if raw is None or raw=='':return None
                value=Decimal(str(raw))
                return value if value.is_finite() else None
            capital=number(79664)
            if capital is not None and capital<=0:capital=None
            default=number(148834)
            parts=[number(i) for i in [148835,148836,148837,148838,148839,149385]]
            total=sum(parts,Decimal(0)) if all(v is not None and v>=0 for v in parts) else None
            default_ratio=default/total if default is not None and default>=0 and total is not None and total>0 and default<=total else None
            raw={'registry':individual_row,'group':group,'requested_cnpj':company.cnpj,'mapping':'CNPJ básico da instituição individual -> conglomerado prudencial oficial; escopo diferente do consolidado CVM','columns':{str(i):record.get(i) for i in [79664,148834,148835,148836,148837,148838,148839,149385]},'provenance':provenance,'metrics':{'capital_ratio':str(capital) if capital is not None else None,'default_ratio':str(default_ratio) if default_ratio is not None else None},'definition':'Inadimplência arrastada / soma das carteiras C1–C5 e não informada, taxonomia IF.data desde 2025; não rotulada como atraso >90 dias.'}
            # Preserve decimal values as exact strings in provenance JSON.
            raw=json.loads(json.dumps(raw,default=str,ensure_ascii=False))
            encoded=canonical(raw)
            month=int(period['dt'])
            end=date(month//100,month%100,calendar.monthrange(month//100,month%100)[1])
            yield {'company_id':company.id,'period_end':end,'institution_code':str(group['c0']),'institution_name':group['c2'],'scope':'prudential_conglomerate' if prudential_code else 'independent_institution','source_url':BASE+'relatorios2025a2030','content_hash':hashlib.sha256(encoded.encode()).hexdigest(),'raw_json':encoded}
