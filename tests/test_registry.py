import base64
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'backend'))
import httpx
import pytest
from app.providers.b3 import resolve, RegistryError

def test_exact_instrument_identity():
    def handler(request):
        if 'GetInitialCompanies' in str(request.url):
            return httpx.Response(200,json={'results':[{'issuingCompany':'PETR','codeCVM':'9512','status':'A','typeBDR':''}]})
        return httpx.Response(200,json={'companyName':'Petrobras','codeCVM':'9512','cnpj':'33000167000101','status':'A','hasQuotation':'S','industryClassification':'Petróleo / Exploração','otherCodes':[{'code':'PETR4','isin':'BRPETRACNPR6'},{'code':'PETR-DEB62','isin':'BRPETRDBS092'}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result=resolve('PETR4',client)
        assert result['cnpj']=='33000167000101'
        assert result['cvm_code']=='9512'
        assert result['isin']=='BRPETRACNPR6'
        with pytest.raises(RegistryError): resolve('PETR5',client)
        with pytest.raises(RegistryError): resolve('PETR11',client)

def test_registry_not_prefix_guess():
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'results':[{'issuingCompany':'XPET','status':'A','codeCVM':'123'}]}))) as client:
        with pytest.raises(RegistryError):resolve('PETR4',client)

def test_alphanumeric_b3_ticker_is_valid():
    def handler(request):
        if 'GetInitialCompanies' in str(request.url):
            return httpx.Response(200,json={'results':[{'issuingCompany':'B3SA','codeCVM':'21610','status':'A'}]})
        return httpx.Response(200,json={'companyName':'B3 S.A.','codeCVM':'21610','cnpj':'09346601000125','status':'A','hasQuotation':'S','otherCodes':[{'code':'B3SA3','isin':'BRB3SAACNOR6'}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert resolve('B3SA3',client)['isin']=='BRB3SAACNOR6'
