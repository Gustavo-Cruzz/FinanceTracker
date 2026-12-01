from datetime import date
from decimal import Decimal
from sqlalchemy import select
from app.models import Company, Asset, Position, FinancialReport, FinancialFact, ShareCapital, now
from app.providers.cvm import CVMError, registry, download, parse_archive, parse_capital, canonical
from app.providers.b3 import resolve

def identity(ticker, client):
    result = resolve(ticker, client)
    official = registry(client).get(result['cvm_code'])
    if not official or official['cnpj'] != result['cnpj']:
        raise CVMError('CNPJ/código CVM divergentes entre B3 e CVM')
    return result

def register_asset(db, ticker, client):
    data = identity(ticker, client)
    company = db.scalar(select(Company).where(Company.cnpj == data['cnpj']))
    if company is None:
        company = Company(name=data['name'], cnpj=data['cnpj'], cvm_code=data['cvm_code'], sector=data['sector'].split(' / ')[0], industry=data['sector'])
        db.add(company)
        db.flush()
    elif company.cvm_code != data['cvm_code']:
        raise CVMError('Identidade da companhia mudou; revisão manual necessária')
    company.securities_json=canonical(data.get('securities',[{'ticker':ticker,'isin':data['isin']}]))
    asset = db.scalar(select(Asset).where(Asset.ticker == ticker))
    if asset is None:
        asset = Asset(company_id=company.id,ticker=ticker,share_class=data['share_class'])
        db.add(asset)
    elif asset.verified_at and asset.company_id != company.id:
        raise CVMError('Vínculo do ativo diverge do cadastro; revisão manual necessária')
    asset.company_id = company.id
    asset.isin = data['isin']
    asset.identity_source = data['source_url']
    asset.verified_at = now()
    asset.active = True
    db.flush()
    return asset

def ingest_archive(db, path, kind, year, companies):
    count = 0
    for data in parse_archive(path, kind, year, set(companies)):
        company = companies[data.pop('cvm_code')]
        facts = data.pop('facts')
        existing = db.scalar(select(FinancialReport).where(FinancialReport.company_id==company.id,FinancialReport.period_end==data['period_end'],FinancialReport.type==kind,FinancialReport.version==data['version'],FinancialReport.scope==data['scope'],FinancialReport.content_hash==data['content_hash']))
        if existing:
            continue
        report = FinancialReport(company_id=company.id, **data)
        db.add(report)
        db.flush()
        for fact in facts:
            fact['amount'] = Decimal(fact['amount'])
            fact['period_start'] = date.fromisoformat(fact['period_start'])
            fact['period_end'] = date.fromisoformat(fact['period_end'])
            db.add(FinancialFact(report_id=report.id, **fact))
        count += 1
    for capital in parse_capital(path,kind,year,set(companies)):
        company=companies[capital.pop('cvm_code')]
        exists=db.scalar(select(ShareCapital.id).where(ShareCapital.company_id==company.id,ShareCapital.period_end==capital['period_end'],ShareCapital.type==kind,ShareCapital.version==capital['version'],ShareCapital.content_hash==capital['content_hash']))
        if not exists:db.add(ShareCapital(company_id=company.id,**capital))
    db.commit()
    return count

def sync_fundamentals(db, client, year=None):
    year = year or date.today().year
    companies = {c.cvm_code:c for c in db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()) if c.cvm_code}
    if not companies:
        return 0
    total = 0
    for target_year in range(year-2, year+1):
        for kind in ['DFP','ITR']:
            path = download(f'DOC/{kind}/DADOS/{kind.lower()}_cia_aberta_{target_year}.zip', client)
            if path:
                total += ingest_archive(db,path,kind,target_year,companies)
    return total
