import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'backend'))
import httpx
import pytest
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Company,Asset,ExternalFundamentalSnapshot
from app.providers.verificaacoes import parse_page,sync_asset,SourceError

HTML='''<html><body><h1>ABEV3</h1><h2>Resumo Executivo</h2><p>O Preço Teto Bazin é uma referência.</p><h4>Preço Atual</h4><span>R$ 15,79</span><h4>Preço Justo Graham</h4><span>R$ 11,61</span><h4>Preço Teto Bazin</h4><span>R$ 12,28</span><h2>Indicadores Fundamentalistas</h2><p>Fundamentos atualizados em: 30/09/2026</p><p>Cotação atualizada em: 13/11/2026</p></body></html>'''

def test_parse_and_reject_wrong_asset_or_changed_markup():
 values=parse_page(HTML,'ABEV3');assert values=={'graham':'11.61','bazin':'12.28','price':'15.79','fundamental_date':'30/09/2026','price_date':'13/11/2026'}
 with pytest.raises(SourceError):parse_page(HTML,'BBAS3')
 with pytest.raises(SourceError):parse_page('<h1>ABEV3</h1>','ABEV3')

def test_blocked_source_does_not_store_bad_data_and_success_is_idempotent():
 engine=create_engine('sqlite://');Base.metadata.create_all(engine)
 with Session(engine) as db:
  c=Company(name='Ambev',sector='Indústria');db.add(c);db.flush();a=Asset(company_id=c.id,ticker='ABEV3',share_class='ON');db.add(a);db.commit()
  with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(403,text='blocked'))) as client:
   with pytest.raises(SourceError,match='HTTP 403'):sync_asset(db,client,a)
  assert db.scalar(select(ExternalFundamentalSnapshot)) is None
  with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text=HTML,headers={'Content-Type':'text/html'}))) as client:
   sync_asset(db,client,a);sync_asset(db,client,a)
  assert len(list(db.scalars(select(ExternalFundamentalSnapshot))))==1
 engine.dispose()
