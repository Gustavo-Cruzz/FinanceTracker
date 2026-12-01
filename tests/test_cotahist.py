import sys,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'backend'))
from datetime import date
from decimal import Decimal
import pytest
from app.providers.cotahist import parse,CotahistError
FIXTURE=Path(__file__).parent/'fixtures'/'cotahist'/'COTAHIST_D30112026.ZIP'

def test_actual_official_closes_and_isin():
    expected={'PETR4':'BRPETRACNPR6','ITUB4':'BRITUBACNPR1','EGIE3':'BREGIEACNOR9','B3SA3':'BRB3SAACNOR6'}
    result=parse(FIXTURE,date(2026,11,30),expected)
    assert result['PETR4']['close']==Decimal('41.83')
    assert result['ITUB4']['close']==Decimal('43.82')
    assert result['EGIE3']['close']==Decimal('27.05')
    assert result['B3SA3']['close']==Decimal('17.25')
    assert all(r['source']=='b3-cotahist' for r in result.values())
    assert len(result['PETR4']['raw_line'])==245
    with pytest.raises(CotahistError,match='ISIN'):parse(FIXTURE,date(2026,11,30),{'PETR4':'BRWRONG12345'})
    with pytest.raises(CotahistError,match='Data'):parse(FIXTURE,date(2026,11,27),expected)

def test_truncated_file_rejected(tmp_path):
    with zipfile.ZipFile(FIXTURE) as original:
        rows=original.read(original.namelist()[0]).splitlines(keepends=True)
    path=tmp_path/'bad.zip'
    with zipfile.ZipFile(path,'w') as archive:archive.writestr('COTAHIST.TXT',b''.join(rows[:-1]))
    with pytest.raises(CotahistError,match='incompleto'):parse(path,date(2026,11,30),{})
