"""CVM sector cohorts, using the same accounting engine and exact reporting dates."""
import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from statistics import median
from types import SimpleNamespace
from sqlalchemy import select,func
from app.models import Company,Asset,Position,HealthScore,FinancialMetric,SectorBenchmark
from app.providers.cvm import registry,download,parse_archive,canonical
from .indicators import Inputs,VERSION as INDICATOR_VERSION
from .scoring.rules import select_model

VERSION='cvm-sector-v1'
METRICS=['roe','roic','net_margin','net_debt_ebitda','fcf_margin','revenue_growth','income_growth','equity_ratio']
SCOPE='Companhias ativas Categoria A negociadas em bolsa no mesmo setor cadastral CVM atual; consolidado, exercício janeiro–dezembro e mesma data-base. Não é ranking de toda a B3, não filtra liquidez e não usa preços fora da carteira.'

def required_periods(reference):
    result={reference}
    for offset in [1,2]:
        result.add(reference.replace(year=reference.year-offset))
        result.add(date(reference.year-offset,12,31))
    return result

def summarize(target,reference,cohort,records):
    if target not in cohort:raise ValueError('Companhia fora da coorte setorial')
    target_company=SimpleNamespace(sector=cohort[target]['sector'],industry='')
    metrics=['roe','net_margin','income_growth','equity_ratio'] if select_model(target_company)=='banking' else METRICS
    values={metric:[] for metric in metrics};excluded={metric:[] for metric in metrics}
    provenance={};own={}
    for code,metadata in sorted(cohort.items()):
        company=SimpleNamespace(sector=metadata['sector'],industry='')
        inputs=Inputs.from_archive_reports(company,records.get(code,[]))
        used=set();result={}
        for metric in metrics:
            inputs.used=set()
            value=inputs.calculate(metric,reference)
            if value is not None:value=value.quantize(Decimal('0.00000001'))
            result[metric]=str(value) if value is not None else None
            used.update(inputs.used)
            if code==target:own[metric]=result[metric];continue
            if value is None:excluded[metric].append(code)
            else:values[metric].append({'cvm_code':code,'name':metadata['name'],'value':str(value)})
        provenance[code]={'name':metadata['name'],'cnpj':metadata['cnpj'],'values':result,'facts':{key:inputs.audit_facts[key] for key in sorted(used)}}
    aggregates=[]
    for metric in metrics:
        numbers=[Decimal(p['value']) for p in values[metric]]
        aggregates.append({'metric_code':metric,'company_value':own.get(metric),'median':str(median(numbers)) if len(numbers)>=3 else None,'minimum':str(min(numbers)) if numbers else None,'maximum':str(max(numbers)) if numbers else None,'sample_count':len(numbers),'eligible_peers':max(0,len(cohort)-1),'excluded_count':len(excluded[metric]),'excluded_cvm_codes':excluded[metric],'peers':values[metric],'note':'Mediana exige ao menos três pares; ausência não recebe zero. Contas/calendário/consolidação incompatíveis são excluídos por indicador.'})
    return aggregates,provenance

def sync_benchmarks(db,client,today=None):
    today=today or date.today()
    held=list(db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()))
    if not held:return 0
    listing=registry(client)
    targets=[]
    for company in held:
        metadata=listing.get(company.cvm_code)
        if not metadata:continue
        score=db.scalar(select(HealthScore).where(HealthScore.company_id==company.id).order_by(HealthScore.evaluated_at.desc(),HealthScore.id.desc()).limit(1))
        reference=score.reference_date if score else db.scalar(select(func.max(FinancialMetric.period_end)).where(FinancialMetric.company_id==company.id))
        if reference and (reference.month,reference.day) in {(3,31),(6,30),(9,30),(12,31)} and reference<=today:
            cohort={code:row for code,row in listing.items() if row['sector']==metadata['sector'] and row.get('category')=='Categoria A'}
            if company.cvm_code not in cohort:continue
            targets.append((company,reference,metadata['sector'],cohort))
    if not targets:return 0
    codes=set().union(*(set(t[3]) for t in targets))
    periods=set().union(*(required_periods(t[1]) for t in targets))
    records=defaultdict(list);files=[]
    for year in sorted({p.year for p in periods}):
        for kind in ['DFP','ITR']:
            path=download(f'DOC/{kind}/DADOS/{kind.lower()}_cia_aberta_{year}.zip',client)
            if not path:continue
            with path.open('rb') as source:fingerprint=hashlib.file_digest(source,'sha256').hexdigest()
            files.append({'source_url':f'https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/{kind}/DADOS/{path.name}','sha256':fingerprint})
            for record in parse_archive(path,kind,year,codes,scope_filter='con',periods=periods,current_only=True):
                records[record['cvm_code']].append(record)
    created=0
    for company,reference,sector,cohort in targets:
        aggregates,provenance=summarize(company.cvm_code,reference,cohort,records)
        payload={'scope':SCOPE,'cohort_asof':date.today().isoformat(),'registry_source':'https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv','sector':sector,'reference_date':reference.isoformat(),'indicator_version':INDICATOR_VERSION,'files':files,'members':provenance}
        encoded=canonical(payload);fingerprint=hashlib.sha256(encoded.encode()).hexdigest()
        exists=db.scalar(select(SectorBenchmark.id).where(SectorBenchmark.company_id==company.id,SectorBenchmark.reference_date==reference,SectorBenchmark.calculation_version==VERSION,SectorBenchmark.input_hash==fingerprint))
        if exists:continue
        db.add(SectorBenchmark(company_id=company.id,reference_date=reference,sector=sector,calculation_version=VERSION,input_hash=fingerprint,summary_json=canonical({'scope':SCOPE,'cohort_asof':date.today().isoformat(),'metrics':aggregates}),provenance_json=encoded));created+=1
    db.commit()
    return created
