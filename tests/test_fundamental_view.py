import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'backend'))
from datetime import date
from decimal import Decimal
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Company,Asset,FinancialMetric,MarketObservation
from app.services.fundamental_view import fundamental_view


def test_ratios_and_checklist_use_consistent_date_and_omit_missing_data():
 engine=create_engine('sqlite://');Base.metadata.create_all(engine)
 with Session(engine) as db:
  company=Company(name='Empresa',sector='Indústria');db.add(company);db.flush()
  asset=Asset(company_id=company.id,ticker='TEST3',share_class='ON');db.add(asset)
  for code,value in {'assets':'1000','equity':'400','cash':'20','net_debt':'180','revenue_ttm':'500','parent_income_ttm':'100','operating_profit_ttm':'120','ebitda_ttm':'150','roe':'0.15','equity_ratio':'0.4','current_assets':'300','current_liabilities':'100'}.items():
   db.add(FinancialMetric(company_id=company.id,period_end=date(2026,9,30),metric_code=code,value=Decimal(value),calculation_version='test',input_hash=code,inputs_json='{}',quality='valid',explanation='test'))
  db.add(MarketObservation(company_id=company.id,price_date=date(2026,11,30),market_cap=Decimal(800),source='test',content_hash='a',raw_json='{}'));db.commit()
  result=fundamental_view(db,'TEST3',date(2026,12,1));rows={r['label']:Decimal(r['value']) for r in result['items']}
  assert rows['P/L']==8 and rows['P/VP']==2 and rows['EV/EBITDA']==Decimal(980)/150
  assert rows['P/Ativo circ. líquido']==Decimal(800)/Decimal(-300) and rows['Dívida bruta / patrimônio']==Decimal('0.5')
  assert all(c['passed'] for c in result['checklist'])
  assert result['graham'] is None and 'Margem bruta' not in rows
  stale=fundamental_view(db,'TEST3',date(2026,12,20));assert stale['market_stale'] and 'P/L' not in {r['label'] for r in stale['items']}
 engine.dispose()

def test_graham_uses_provider_price_and_owner_equity_for_single_class():
 import json
 from app.models import ShareCapital,FinancialReport,FinancialFact
 engine=create_engine('sqlite://');Base.metadata.create_all(engine)
 with Session(engine) as db:
  company=Company(name='Empresa',sector='Indústria');db.add(company);db.flush()
  db.add(Asset(company_id=company.id,ticker='TEST3',share_class='ON'))
  for code,value in {'assets':'1000','equity':'400','parent_income_ttm':'100'}.items():
   db.add(FinancialMetric(company_id=company.id,period_end=date(2026,9,30),metric_code=code,value=Decimal(value),calculation_version='test',input_hash=code,inputs_json='{}',quality='valid',explanation='test'))
  db.add(ShareCapital(company_id=company.id,period_end=date(2026,9,30),type='ITR',version=1,common_issued=100,preferred_issued=0,common_treasury=0,preferred_treasury=0,source_url='test',content_hash='x',raw_json='{}'))
  report=FinancialReport(company_id=company.id,period_end=date(2026,9,30),type='ITR',version=1,scope='con',source_url='test',content_hash='x');db.add(report);db.flush()
  db.add(FinancialFact(report_id=report.id,statement='BPP',account_code='2.03.09',description='Participação dos Acionistas Não Controladores',amount=40,period_start=date(2026,9,30),period_end=date(2026,9,30),period_type='stock',fiscal_order='ÚLTIMO',raw_json='{}'))
  db.add(MarketObservation(company_id=company.id,price_date=date(2026,11,30),market_cap=Decimal(1000),source='brapi-v2',content_hash='a',raw_json=json.dumps({'data':{'regularMarketPrice':10}})));db.commit()
  result=fundamental_view(db,'TEST3',date(2026,12,1));items={x['label']:Decimal(x['value']) for x in result['items']}
  assert items['LPA']==1 and items['VPA']==Decimal('3.6')
  assert Decimal(result['graham']['graham'])==9 and Decimal(result['graham']['upside'])==Decimal('-0.1')
  capital=db.query(ShareCapital).first();capital.preferred_issued=1;db.commit()
  assert fundamental_view(db,'TEST3',date(2026,12,1))['graham'] is None
 engine.dispose()
