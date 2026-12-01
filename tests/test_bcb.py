import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'backend'))
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
import httpx
import pytest
from app.providers.bcb import observations,IFDataError
FIXTURES=Path(__file__).parent/'fixtures'/'bcb'

def transport(request):
    name='catalog.json' if request.url.path.endswith('relatorios2025a2030') else request.url.params['nomeArquivo'].split('/')[-1]
    return httpx.Response(200,content=(FIXTURES/name).read_bytes())

def test_real_bcb_mapping_ratios_and_exact_values(tmp_path,monkeypatch):
    monkeypatch.setenv('CVM_CACHE_DIR',str(tmp_path))
    company=SimpleNamespace(id=1,cnpj='60872504000123')
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        records=list(observations(client,[company],date(2026,9,30)))
    assert len(records)==1
    record=records[0]
    assert record['institution_code']=='1000080099'
    assert record['period_end']==date(2026,6,30)
    assert record['scope']=='prudential_conglomerate'
    raw=json.loads(record['raw_json'])
    assert raw['registry']['c0']=='60872504'
    assert raw['registry']['c15']==raw['group']['c15']=='C0080099'
    assert Decimal(raw['metrics']['capital_ratio'])==Decimal('0.153516322031136')
    expected=Decimal('27754118178.12')/Decimal('804685057351.94986')
    assert Decimal(raw['metrics']['default_ratio'])==expected
    assert 'não rotulada como atraso >90 dias' in raw['definition']

def test_no_fuzzy_name_match_for_bank(tmp_path,monkeypatch):
    monkeypatch.setenv('CVM_CACHE_DIR',str(tmp_path))
    company=SimpleNamespace(id=1,cnpj='00000000000191')
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        assert list(observations(client,[company],date(2026,9,30)))==[]

def test_taxonomy_change_blocks_unsupported_metric(tmp_path,monkeypatch):
    monkeypatch.setenv('CVM_CACHE_DIR',str(tmp_path))
    def changed(request):
        response=transport(request)
        if request.url.params.get('nomeArquivo','').endswith('info202606.json'):
            rows=response.json();rows[0]['n']='Unknown column';return httpx.Response(200,json=rows)
        return response
    with httpx.Client(transport=httpx.MockTransport(changed)) as client:
        with pytest.raises(IFDataError):list(observations(client,[SimpleNamespace(id=1,cnpj='60872504000123')],date(2026,9,30)))
