"""Fundamental ratios calculated from a single consolidated reference date."""
import json
from datetime import date
from decimal import Decimal
from sqlalchemy import select
from app.models import Asset,Company,Price,FinancialMetric,ShareCapital,ExternalFundamentalSnapshot,ManualBazin
from app.services.indicators import Inputs,normalized
from app.services.market import latest_observation
from app.services.scoring.engine import latest_metrics
from app.services.scoring.rules import select_model


def fundamental_view(db,ticker,today=None):
    today=today or date.today()
    asset=db.scalar(select(Asset).where(Asset.ticker==ticker))
    if asset is None:return None
    company=db.get(Company,asset.company_id)
    metrics=latest_metrics(db,company.id)
    dates=[d for d,code in metrics if code=='assets' and d<=today]
    ref=max(dates) if dates else None
    market=latest_observation(db,company.id,today)
    price=db.scalar(select(Price).where(Price.asset_id==asset.id,Price.price_date<=today).order_by(Price.price_date.desc(),Price.id.desc()).limit(1))
    cap=market.market_cap if market and (today-market.price_date).days<=7 else None
    def get(code):
        row=metrics.get((ref,code)) if ref else None
        return row.value if row and row.quality=='valid' else None
    def div(a,b,positive=True):
        return a/b if a is not None and b is not None and (b>0 if positive else b!=0) else None
    equity,assets,netdebt=get('equity'),get('assets'),get('net_debt')
    revenue,income,ebit,ebitda=get('revenue_ttm'),get('parent_income_ttm'),get('operating_profit_ttm'),get('ebitda_ttm')
    current_assets,current_liabilities=get('current_assets'),get('current_liabilities')
    cash=get('cash');gross=netdebt+cash if netdebt is not None and cash is not None else None
    ev=cap+netdebt if cap is not None and netdebt is not None else None
    working=current_assets-current_liabilities if current_assets is not None and current_liabilities is not None else None
    netcurrent=working-(assets-equity-current_liabilities) if working is not None and assets is not None and equity is not None else None
    bank=select_model(company) in ('banking',None)
    rows=[]
    def add(group,label,value,formula,unit='ratio'):
        if value is not None and value.is_finite():rows.append({'group':group,'label':label,'value':str(value),'formula':formula,'unit':unit})
    for label,numerator,denominator,formula in [
        ('P/L',cap,income,'Capitalização / lucro TTM da controladora'),('P/VP',cap,equity,'Capitalização / patrimônio líquido consolidado'),('P/Receita',cap,revenue,'Capitalização / receita TTM'),('P/Ativo',cap,assets,'Capitalização / ativo total'),('P/Capital de giro',cap,working,'Capitalização / (ativo circulante − passivo circulante)'),('P/Ativo circ. líquido',cap,netcurrent,'Capitalização / (ativo circulante − passivo total)')]:
        add('Valuation',label,div(numerator,denominator,positive=label not in {'P/Capital de giro','P/Ativo circ. líquido'}),formula)
    inputs=Inputs(db,company.id) if ref else None
    gross_profit=None
    if inputs:
        inputs.codes['gross_profit']=('DRE','3.03')
        gross_profit=inputs.ttm('gross_profit',ref)
    if not bank:
        add('Eficiência','Margem bruta',div(gross_profit,revenue),'Lucro bruto TTM / receita TTM','percent')
        for label,num,den,formula in [('EV/EBITDA',ev,ebitda,'(Capitalização + dívida líquida) / EBITDA TTM calculado'),('EV/EBIT',ev,ebit,'(Capitalização + dívida líquida) / EBIT TTM'),('P/EBITDA',cap,ebitda,'Capitalização / EBITDA TTM calculado'),('P/EBIT',cap,ebit,'Capitalização / EBIT TTM')]:add('Valuation',label,div(num,den),formula)
        for label,num in [('Margem EBITDA',ebitda),('Margem EBIT',ebit)]:add('Eficiência',label,div(num,revenue),label+' = resultado TTM / receita TTM','percent')
    add('Eficiência','Margem líquida',get('net_margin'),'Lucro líquido consolidado TTM / receita TTM','percent')
    add('Eficiência','Giro dos ativos',div(revenue,assets),'Receita TTM / ativo total no fim do período')
    add('Rentabilidade','ROE',get('roe'),'Lucro TTM / patrimônio líquido médio','percent')
    add('Rentabilidade','ROA',div(get('net_income_ttm'),assets),'Lucro líquido TTM / ativo total no fim do período','percent')
    if not bank:add('Rentabilidade','ROIC',get('roic'),'NOPAT / capital financeiro médio','percent')
    add('Endividamento','Liquidez corrente',get('current_ratio'),'Ativo circulante / passivo circulante')
    if not bank:
        add('Endividamento','Dívida líquida / EBITDA',get('net_debt_ebitda'),'Dívida financeira líquida / EBITDA TTM calculado')
        add('Endividamento','Dívida líquida / EBIT',div(netdebt,ebit),'Dívida financeira líquida / EBIT TTM')
        add('Endividamento','Dívida líquida / patrimônio',div(netdebt,equity),'Dívida financeira líquida / patrimônio líquido')
        add('Endividamento','Dívida bruta / patrimônio',div(gross,equity),'Empréstimos e financiamentos / patrimônio líquido')
    add('Endividamento','Patrimônio / ativos',get('equity_ratio'),'Patrimônio líquido / ativo total','percent')
    add('Endividamento','Passivos / ativos',div(assets-equity if assets is not None and equity is not None else None,assets),'(Ativo total − patrimônio líquido) / ativo total','percent')
    # Infer shares only from a same-response provider price and market cap,
    # when the issuer has one outstanding share class.
    valuation=None
    capital=db.scalar(select(ShareCapital).where(ShareCapital.company_id==company.id,ShareCapital.period_end<=today).order_by(ShareCapital.period_end.desc(),ShareCapital.version.desc(),ShareCapital.ingested_at.desc(),ShareCapital.id.desc()).limit(1))
    if market and market.source=='brapi-v2' and cap is not None and capital and (today-capital.period_end).days<=180 and ref and income is not None:
        issued=capital.common_issued-capital.common_treasury;pref=capital.preferred_issued-capital.preferred_treasury
        one_class=(issued>0 and pref==0 and ticker.endswith('3')) or (pref>0 and issued==0 and ticker.endswith('4'))
        data=json.loads(market.raw_json).get('data',{})
        try:provider_price=Decimal(str(data.get('regularMarketPrice')))
        except Exception:provider_price=Decimal(0)
        report=inputs.reports.get(ref) if inputs else None
        facts=[f for f in inputs.facts.get(report.id,[]) if f.statement=='BPP' and f.period_end==ref and normalized(f.fiscal_order)=='ultimo'] if report else []
        attributed=[f for f in facts if 'patrimonio liquido atribuido ao controlador' in normalized(f.description)]
        minorities=[f for f in facts if 'participacao dos acionistas nao controladores' in normalized(f.description)]
        parent_equity=attributed[0].amount if len(attributed)==1 else equity-minorities[0].amount if equity is not None and len(minorities)==1 else None
        if one_class and provider_price.is_finite() and provider_price>0 and parent_equity is not None:
            count=cap/provider_price;lpa=income/count;vpa=parent_equity/count
            add('Valuation','LPA',lpa,'Lucro TTM da controladora / ações estimadas por capitalização e cotação brapi','money')
            add('Valuation','VPA',vpa,'Patrimônio da controladora / ações estimadas por capitalização e cotação brapi','money')
            if lpa>0 and vpa>0:
                graham=(Decimal('22.5')*lpa*vpa).sqrt()
                valuation={'graham':str(graham),'upside':str(graham/provider_price-1),'capital_date':capital.period_end,'price_date':market.price_date,'formula':'√(22,5 × LPA × VPA); upside = Graham / cotação brapi − 1','shares_note':'Ações estimadas pela capitalização e cotação brapi da mesma observação; uma única classe em circulação.'}
    if ref:
        for code,label in [('revenue_ttm','Receita'),('net_income_ttm','Lucro')]:
            old=metrics.get((ref.replace(year=ref.year-5),code));current=get(code)
            if old and old.quality=='valid' and old.value is not None and old.value>0 and current is not None and current>0:
                growth=(current/old.value)**(Decimal(1)/Decimal(5))-1
                add('Crescimento',f'CAGR {label.lower()} 5 anos',growth,'(Valor TTM atual / valor TTM há cinco anos)^(1/5) − 1','percent')
    checks=[]
    if ref:
        quarters=[];year=ref.year;month=ref.month
        for _ in range(20):
            from calendar import monthrange
            day=date(year,month,monthrange(year,month)[1]);record=metrics.get((day,'net_income_quarter'))
            if record is None or record.quality!='valid' or record.value is None:break
            quarters.append(record.value);month-=3
            if month<=0:month+=12;year-=1
        if len(quarters)==20:checks.append({'label':'Lucro nos últimos 20 trimestres','passed':all(v>0 for v in quarters),'detail':'Lucro líquido consolidado nos últimos 20 trimestres completos'})
    if get('roe') is not None:checks.append({'label':'ROE acima de 10%','passed':get('roe')>Decimal('0.10'),'detail':'ROE TTM sobre patrimônio médio'})
    if not bank and gross is not None and equity is not None and equity>0:checks.append({'label':'Dívida financeira bruta menor que o patrimônio','passed':gross<equity,'detail':'Empréstimos e financiamentos; não inclui automaticamente arrendamentos'})
    from app.models import AssetQuote
    from app.services.market_data import dividends_12m
    quote=db.get(AssetQuote,asset.id)
    current_price=quote.price if quote is not None else (price.close if price else None)
    dps=dividends_12m(db,asset.id,today)
    dividend_data=None
    if dps is not None:
        dy=dps/current_price if current_price else None
        add('Valuation','Dividend yield 12m',dy,'Proventos por ação com data-com nos últimos 12 meses / cotação atual','percent')
        dividend_data={'per_share_12m':str(dps),'yield':str(dy) if dy is not None else None,'bazin':str(dps/Decimal('0.06')) if dps>0 else None,'formula':'Preço teto de Bazin = proventos por ação em 12 meses / 6%','source':'brapi'}
    external=db.scalar(select(ExternalFundamentalSnapshot).where(ExternalFundamentalSnapshot.asset_id==asset.id).order_by(ExternalFundamentalSnapshot.observed_at.desc(),ExternalFundamentalSnapshot.id.desc()).limit(1))
    external_data={'source_url':external.source_url,'observed_at':external.observed_at,'values':json.loads(external.data_json)} if external else None
    manual=db.get(ManualBazin,asset.id)
    return {'dividends':dividend_data,'current_price':str(current_price) if current_price is not None else None,'manual_bazin':{'value':str(manual.value),'updated_at':manual.updated_at} if manual else None,'external':external_data,'ticker':ticker,'reference_date':ref,'stale':ref is None or (today-ref).days>180,'market_date':market.price_date if market else None,'market_source':market.source if market else None,'market_stale':cap is None,'price':price.close if price else None,'price_date':price.price_date if price else None,'items':rows,'checklist':checks,'graham':valuation,'note':'Múltiplos por capitalização usam patrimônio consolidado e EBITDA calculado; podem diferir de outros fornecedores. Não são recomendação.'}
