"""Public B3 issuer/instrument registry. No ticker-prefix inference of identity."""
import base64
import json
import re
import httpx

BASE = 'https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/'

class RegistryError(ValueError):
    pass

def request(client: httpx.Client, method: str, parameters: dict):
    encoded = base64.b64encode(json.dumps(parameters, separators=(',', ':')).encode()).decode()
    response = client.get(BASE + method + '/' + encoded)
    if response.status_code != 200:
        raise RegistryError(f'Cadastro B3 indisponível (HTTP {response.status_code})')
    return response.json()

def resolve(ticker: str, client: httpx.Client):
    if not re.fullmatch(r'[A-Z][A-Z0-9]{3}[3-8]', ticker):
        raise RegistryError('Informe uma ação brasileira, por exemplo PETR4')
    result = request(client, 'GetInitialCompanies', {'language':'pt-br','pageNumber':1,'pageSize':100,'company':ticker[:4]})
    candidates = [r for r in result.get('results', []) if r.get('issuingCompany') == ticker[:4] and r.get('status') == 'A' and not r.get('typeBDR')]
    verified = []
    for candidate in candidates:
        detail = request(client, 'GetDetail', {'codeCVM':candidate['codeCVM'],'language':'pt-br'})
        for code in detail.get('otherCodes', []):
            isin = code.get('isin', '')
            if code.get('code') == ticker and isin.startswith('BR') and isin[6:8] == 'AC' and detail.get('status') == 'A' and detail.get('hasQuotation') == 'S':
                verified.append({'ticker':ticker,'isin':isin,'cnpj':str(detail['cnpj']).zfill(14),'cvm_code':str(int(detail['codeCVM'])), 'name':detail['companyName'],'sector':detail.get('industryClassification') or 'Não classificado','source_url':BASE+'GetDetail','securities':[{'ticker':item['code'],'isin':item['isin']} for item in detail.get('otherCodes',[]) if re.fullmatch(r'[A-Z][A-Z0-9]{3}[3-8]',item.get('code','')) and item.get('isin','').startswith('BR') and item['isin'][6:8]=='AC'],'share_class':{'3':'ON','4':'PN','5':'PNA','6':'PNB','7':'PNC','8':'PND'}[ticker[-1]]})
    if len(verified) != 1:
        raise RegistryError('Ação brasileira ativa não confirmada no cadastro B3')
    return verified[0]
