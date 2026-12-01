import sys,hashlib,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'backend'))
from datetime import date
from decimal import Decimal
from app.services.benchmark import summarize,required_periods
from app.services.indicators import Inputs
from app.providers.cvm import parse_archive
from types import SimpleNamespace


def reports(code,income):
    result=[]
    for year in [2024,2025]:
        facts=[]
        end=date(year,12,31)
        for statement,account,description,value,start in [('BPP','2.03','Patrimônio Líquido Consolidado','500',end),('DRE','3.11','Lucro/Prejuízo Consolidado do Período',income,date(year,1,1))]:
            facts.append({'statement':statement,'account_code':account,'description':description,'amount':value,'period_start':start.isoformat(),'period_end':end.isoformat(),'period_type':'stock' if statement=='BPP' else 'flow','fiscal_order':'ÚLTIMO','raw_json':json.dumps({'fixture_cvm':code,'year':year,'account':account,'value':value})})
        result.append({'cvm_code':code,'scope':'con','period_end':end,'type':'DFP','version':1,'source_url':'https://cvm.example/synthetic-test','content_hash':hashlib.sha256(json.dumps(facts).encode()).hexdigest(),'facts':facts})
    return result


def test_peer_median_excludes_target_and_preserves_missing_values():
    cohort={code:{'sector':'Indústria de teste','name':code,'cnpj':code} for code in ['own','peer1','peer2','peer3']}
    data={code:reports(code,income) for code,income in [('own','400'),('peer1','50'),('peer2','100'),('peer3','150')]}
    metrics,provenance=summarize('own',date(2025,12,31),cohort,data)
    roe=next(m for m in metrics if m['metric_code']=='roe')
    assert Decimal(roe['company_value'])==Decimal('.8')
    assert Decimal(roe['median'])==Decimal('.2')
    assert roe['sample_count']==3 and roe['eligible_peers']==3
    assert {p['cvm_code'] for p in roe['peers']}=={'peer1','peer2','peer3'}
    debt=next(m for m in metrics if m['metric_code']=='net_debt_ebitda')
    assert debt['median'] is None and debt['sample_count']==0 and debt['excluded_count']==3
    assert provenance['peer1']['facts']
    assert all(f['source_url'].startswith('https://cvm.example/') for f in provenance['peer1']['facts'].values())


def test_three_peer_minimum_and_no_data_are_explicit():
    cohort={code:{'sector':'Teste','name':code,'cnpj':code} for code in ['own','peer1','peer2','missing']}
    metrics,_=summarize('own',date(2025,12,31),cohort,{code:reports(code,'100') for code in ['own','peer1','peer2']})
    roe=next(m for m in metrics if m['metric_code']=='roe')
    assert roe['median'] is None and roe['sample_count']==2 and roe['excluded_cvm_codes']==['missing']


def test_same_real_cvm_engine_and_filtered_scope():
    root=Path(__file__).parent/'fixtures'/'cvm'
    records=[]
    reference=date(2025,9,30)
    for kind,year in [('ITR',2023),('DFP',2023),('ITR',2024),('DFP',2024),('ITR',2025)]:
        records.extend(parse_archive(root/f'{kind.lower()}_cia_aberta_{year}.zip',kind,year,{'9512'},scope_filter='con',periods=required_periods(reference),current_only=True))
    assert records and all(r['scope']=='con' for r in records)
    assert all(f['fiscal_order']=='ÚLTIMO' for r in records for f in r['facts'])
    inputs=Inputs.from_archive_reports(SimpleNamespace(sector='Petróleo e Gás',industry=''),records)
    assert inputs.calculate('revenue_ttm',reference)==Decimal('491446000000')
    assert inputs.calculate('revenue_quarter',reference) is None  # previous quarter intentionally outside benchmark window
    assert inputs.calculate('roe',reference) is not None
    assert inputs.calculate('income_growth',reference) is not None

def test_banks_do_not_get_industrial_comparison_ratios():
    cohort={code:{'sector':'Bancos','name':code,'cnpj':code} for code in ['own','peer']}
    rows,_=summarize('own',date(2025,12,31),cohort,{})
    assert {r['metric_code'] for r in rows}=={'roe','net_margin','income_growth','equity_ratio'}
