import os
import json
import secrets
import httpx
from decimal import Decimal
from datetime import date
from typing import Annotated, Literal
import base64
import binascii
import uuid
from fastapi import Depends, FastAPI, HTTPException, status, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .database import session
from .models import Asset, Company, Position, Price, Job, FinancialReport, FinancialFact, FinancialMetric, ManualBazin, Trade, LedgerEvent
from .services import ledger
from .providers.b3_extrato import ExtratoError, MAX_BYTES
from .services.fundamentals import register_asset
from .providers.cvm import CVMError
from .providers.b3 import RegistryError

def exact_json(value, status_code=200):
    return JSONResponse(jsonable_encoder(value, custom_encoder={Decimal: str}), status_code=status_code)

app = FastAPI(title='Carteira BR', version='0.1.0')
security = HTTPBasic(auto_error=False)

def authenticated(request: Request, credentials: Annotated[HTTPBasicCredentials | None, Depends(security)], db: Annotated[Session, Depends(session)]):
    from .services.auth import authenticate
    authenticate(request,credentials,db)

DB = Annotated[Session, Depends(session)]
private = [Depends(authenticated)]

class PositionInput(BaseModel):
    ticker: str = Field(pattern=r'^[A-Z][A-Z0-9]{3}([3-8]|11)$')
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=8)
    average_price: Decimal = Field(ge=0, max_digits=20, decimal_places=8)

class PositionEdit(BaseModel):
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=8)
    average_price: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=8)

@app.get('/healthz')
def healthz(db: DB):
    db.execute(select(1))
    return {'status': 'ok'}

@app.post('/api/v1/positions', dependencies=private, status_code=201)
def create_position(data: PositionInput, db: DB):
    asset = db.scalar(select(Asset).where(Asset.ticker == data.ticker))
    if not asset or not asset.verified_at:
        try:
            with httpx.Client(timeout=30, follow_redirects=True) as client:
                asset = register_asset(db, data.ticker, client)
        except (CVMError, RegistryError) as exc:
            db.rollback()
            raise HTTPException(422, str(exc))
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            db.rollback()
            raise HTTPException(503, 'Cadastro B3/CVM indisponível. Tente novamente mais tarde.')
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'Ativo cadastrado simultaneamente. Atualize a carteira.')
    managed_or_pending = db.scalar(select(Trade.id).where(Trade.ticker == data.ticker).limit(1))
    position = Position(asset_id=asset.id, quantity=data.quantity, average_price=data.average_price)
    db.add(position)
    db.add(Job(job_type='initial_sync', status='queued'))
    try:
        if managed_or_pending:
            ledger.reconcile(db)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Ativo já cadastrado. Edite a posição existente.')
    # Price and chart right away when brapi is configured; balance sheets follow in the worker.
    from .services.market_data import on_new_position
    try:
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            warnings = on_new_position(db, client, asset)
    except Exception:
        db.rollback()
        warnings = ['Cotação imediata indisponível; o worker tentará novamente.']
    return exact_json({'id': position.id, **data.model_dump(), 'warnings': warnings}, 201)

@app.patch('/api/v1/positions/{position_id}', dependencies=private)
def edit_position(position_id: int, data: PositionEdit, db: DB):
    position = db.get(Position, position_id)
    if not position:
        raise HTTPException(404, 'Posição não encontrada')
    if position.ledger_managed:
        raise HTTPException(409, 'Posição calculada pelas operações. Corrija em Aportes.')
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is None:
            raise HTTPException(422, 'Quantidade e preço não podem ser nulos')
        setattr(position, field, value)
    ledger.reconcile(db)
    db.commit()
    return exact_json({'id': position.id, 'quantity': position.quantity, 'average_price': position.average_price})

@app.delete('/api/v1/positions/{position_id}', dependencies=private, status_code=204)
def delete_position(position_id: int, db: DB):
    position = db.get(Position, position_id)
    if not position:
        raise HTTPException(404, 'Posição não encontrada')
    if position.ledger_managed:
        raise HTTPException(409, 'Posição calculada pelas operações. Corrija em Aportes.')
    db.delete(position)
    db.commit()

@app.get('/api/v1/portfolio', dependencies=private)
def portfolio(db: DB):
    from .services.portfolio import summary
    return exact_json(summary(db))

@app.get('/api/v1/assets/{ticker}', dependencies=private)
def asset_details(ticker: str, db: DB):
    asset = db.scalar(select(Asset).where(Asset.ticker == ticker))
    if not asset:
        raise HTTPException(404, 'Ativo não encontrado')
    company = db.get(Company, asset.company_id)
    return {'ticker': asset.ticker, 'company_id': company.id, 'name': company.name, 'sector': company.sector, 'cnpj': company.cnpj, 'cvm_code': company.cvm_code, 'isin':asset.isin, 'identity_source':asset.identity_source, 'verified_at':asset.verified_at}

@app.get('/api/v1/assets/{ticker}/prices', dependencies=private)
def prices(ticker: str, db: DB):
    asset = db.scalar(select(Asset).where(Asset.ticker == ticker))
    if not asset:
        raise HTTPException(404, 'Ativo não encontrado')
    return exact_json([{'date': p.price_date, 'close': p.close, 'source': p.source} for p in db.scalars(select(Price).where(Price.asset_id == asset.id).order_by(Price.price_date.desc()).limit(1000))])

@app.get('/api/v1/jobs', dependencies=private)
def jobs(db: DB):
    return [{'id': j.id, 'job_type': j.job_type, 'scheduled_date':j.scheduled_date, 'started_at': j.started_at, 'finished_at': j.finished_at, 'status': j.status, 'error_message': j.error_message} for j in db.scalars(select(Job).order_by(Job.id.desc()).limit(100))]

@app.get('/api/v1/companies/{company_id}/reports', dependencies=private)
def reports(company_id: int, db: DB):
    if not db.get(Company, company_id):
        raise HTTPException(404, 'Empresa não encontrada')
    return [{'id':r.id,'period_end':r.period_end,'type':r.type,'version':r.version,'scope':r.scope,'source_url':r.source_url,'content_hash':r.content_hash,'disclosed_at':r.disclosed_at,'ingested_at':r.ingested_at} for r in db.scalars(select(FinancialReport).where(FinancialReport.company_id==company_id).order_by(FinancialReport.period_end.desc(),FinancialReport.version.desc(),FinancialReport.id.desc()).limit(500))]

@app.get('/api/v1/reports/{report_id}/facts', dependencies=private)
def report_facts(report_id: int, db: DB, offset: int = 0, limit: int = 100):
    if not db.get(FinancialReport,report_id):
        raise HTTPException(404, 'Relatório não encontrado')
    if offset < 0 or not 1 <= limit <= 500:
        raise HTTPException(422, 'Paginação inválida')
    return exact_json([{'id':f.id,'statement':f.statement,'account_code':f.account_code,'description':f.description,'amount':f.amount,'period_start':f.period_start,'period_end':f.period_end,'period_type':f.period_type,'fiscal_order':f.fiscal_order,'raw':json.loads(f.raw_json)} for f in db.scalars(select(FinancialFact).where(FinancialFact.report_id==report_id).order_by(FinancialFact.id).offset(offset).limit(limit))])

@app.get('/api/v1/companies/{company_id}/metrics', dependencies=private)
def company_metrics(company_id: int, db: DB):
    if not db.get(Company,company_id):
        raise HTTPException(404, 'Empresa não encontrada')
    rows=db.scalars(select(FinancialMetric).where(FinancialMetric.company_id==company_id).order_by(FinancialMetric.period_end.desc(),FinancialMetric.calculated_at.desc(),FinancialMetric.id.desc()))
    seen=set()
    result=[]
    for metric in rows:
        key=(metric.period_end,metric.metric_code)
        if key in seen:
            continue
        seen.add(key)
        result.append({'id':metric.id,'period_end':metric.period_end,'metric_code':metric.metric_code,'value':metric.value,'calculation_version':metric.calculation_version,'quality':metric.quality,'explanation':metric.explanation,'inputs':json.loads(metric.inputs_json),'calculated_at':metric.calculated_at})
    latest=max((m['period_end'] for m in result),default=None)
    return exact_json({'company_id':company_id,'reference_date':latest,'stale':latest is None or (date.today()-latest).days>180,'source':'CVM ITR/DFP','metrics':result})

class ManualBazinInput(BaseModel):
    value: Decimal = Field(gt=0, max_digits=20, decimal_places=8)

@app.post('/api/v1/assets/{ticker}/manual-bazin', dependencies=private)
def set_manual_bazin(ticker: str, data: ManualBazinInput, db: DB):
    from .models import now
    asset=db.scalar(select(Asset).where(Asset.ticker==ticker))
    if not asset:raise HTTPException(404,'Ativo não encontrado')
    record=db.get(ManualBazin,asset.id)
    if record:record.value=data.value;record.updated_at=now()
    else:record=ManualBazin(asset_id=asset.id,value=data.value);db.add(record)
    db.commit()
    return exact_json({'value':record.value,'updated_at':record.updated_at})

@app.delete('/api/v1/assets/{ticker}/manual-bazin', dependencies=private, status_code=204)
def delete_manual_bazin(ticker: str, db: DB):
    asset=db.scalar(select(Asset).where(Asset.ticker==ticker))
    if not asset:raise HTTPException(404,'Ativo não encontrado')
    record=db.get(ManualBazin,asset.id)
    if record:db.delete(record);db.commit()
    return None

@app.get('/api/v1/assets/{ticker}/fundamental-view', dependencies=private)
def asset_fundamental_view(ticker: str, db: DB):
    from .services.fundamental_view import fundamental_view
    result=fundamental_view(db,ticker)
    if result is None:raise HTTPException(404,'Ativo não encontrado')
    return exact_json(result)

@app.get('/api/v1/sources', dependencies=private)
def data_sources():
    return {'schedule':'Diariamente após '+os.environ.get('APP_SYNC_HOUR','23')+'h, '+os.environ.get('APP_TIMEZONE','America/Sao_Paulo')+'; execução pendente retomada após reinício',
            'sources':[{'name':'B3 COTAHIST','purpose':'Fechamento oficial diário sem token; preços não ajustados por proventos. Arquivo público por pregão.','url':'https://www.b3.com.br/pt_br/market-data-e-indices/servicos-de-dados/market-data/historico/mercado-a-vista/cotacoes-historicas/'},{'name':'B3','purpose':'Identidade da ação, ISIN, CNPJ e setor','url':'https://www.b3.com.br/pt_br/produtos-e-servicos/negociacao/renda-variavel/empresas-listadas.htm'},
                       {'name':'CVM','purpose':'Cadastro e balanços ITR/DFP; arquivos consultados diariamente, publicação da base semanal','url':'https://dados.cvm.gov.br/dataset/cia_aberta-doc-itr'},
                       {'name':'BCB IF.data','purpose':'Capital e crédito bancário, com vínculo oficial ao conglomerado prudencial e taxonomia desde 2025','url':'https://www3.bcb.gov.br/ifdata/'},
                       {'name':'brapi v2','purpose':'Cotação com atraso durante o pregão, capitalização de mercado, histórico diário desde o cadastro, busca de tickers e, em planos pagos, proventos. Consultas limitadas à cota mensal do plano.','url':'https://brapi.dev/docs','token_configured':bool(os.environ.get('BRAPI_TOKEN'))}],
            'free_plan_note':'Fechamentos B3, dados CVM e BCB não exigem token. Com um token gratuito da brapi a carteira ganha cotação durante o pregão, histórico de 3 meses e múltiplos de valuation; o plano é definido em BRAPI_PLAN e a cota mensal nunca é gasta além de 90% automaticamente.'}

@app.get('/api/v1/score-rules', dependencies=private)
def score_rules(db: DB):
    from .models import ScoreRule
    from .services.scoring.rules import default_rules
    records=[{'id':r.id,'sector_model':r.sector_model,'model_version':r.model_version,'rules':json.loads(r.rules_json),'created_at':r.created_at} for r in db.scalars(select(ScoreRule).order_by(ScoreRule.id.desc()))]
    present={r['sector_model'] for r in records}
    records.extend({'id':None,'sector_model':model,'model_version':'preliminar-v1','rules':default_rules(model),'created_at':None} for model in ['industrial','banking','utilities'] if model not in present)
    return records

class RuleInput(BaseModel):
    sector_model: str
    model_version: str = Field(min_length=1,max_length=40)
    description: str = Field(default='',max_length=500)
    criteria: list[dict] = Field(min_length=1,max_length=20)

@app.post('/api/v1/score-rules', dependencies=private, status_code=201)
def create_score_rule(data: RuleInput, db: DB):
    from .models import ScoreRule
    from .providers.cvm import canonical
    from .services.scoring.rules import validate_rules
    rules=data.model_dump(exclude={'sector_model'})
    try:
        validate_rules(data.sector_model,rules)
    except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
        raise HTTPException(422,str(exc))
    from .services.scoring.engine import ensure_defaults
    ensure_defaults(db)
    if db.scalar(select(ScoreRule.id).where(ScoreRule.sector_model==data.sector_model,ScoreRule.model_version==data.model_version)):
        raise HTTPException(409,'Versão já existe. Publique uma nova versão para preservar o histórico.')
    record=ScoreRule(sector_model=data.sector_model,model_version=data.model_version,rules_json=canonical(rules))
    db.add(record)
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Versão cadastrada simultaneamente. Use outro identificador.')
    return {'id':record.id,'sector_model':record.sector_model,'model_version':record.model_version}

@app.get('/api/v1/companies/{company_id}/health', dependencies=private)
def company_health(company_id: int, db: DB):
    from .models import HealthScore,ScoreDetail,ScoreRule,MarketObservation
    from .services.market import latest_observation
    from .services.scoring.rules import select_model
    company=db.get(Company,company_id)
    if not company:raise HTTPException(404,'Empresa não encontrada')
    model=select_model(company)
    records=list(db.scalars(select(HealthScore).where(HealthScore.company_id==company_id).order_by(HealthScore.evaluated_at.desc(),HealthScore.id.desc()).limit(90)))
    if not records or model is None:
        return {'company_id':company_id,'sector_model':model,'score':None,'classification':'Não avaliado','reference_date':None,'stale':True,'details':[],'alerts':[],'missing':['Primeira avaliação pendente' if model else 'Setor sem modelo validado'],'history':[],'peers':[],'comparison_scope':'Empresas cadastradas da mesma indústria B3; não representa o setor inteiro'}
    record=records[0]
    stale=record.stale or (date.today()-record.reference_date).days>180
    inputs=json.loads(record.inputs_json)
    if inputs.get('market_source')=='cvm-capital+b3-close':stale=True
    market_date=inputs.get('market_date')
    # Old market data only invalidates a score that actually used valuation criteria.
    market_used=any((inputs.get('values') or {}).get(code) is not None for code in ('price_earnings','ev_ebitda'))
    if market_used and (not market_date or (date.today()-date.fromisoformat(market_date)).days>7):stale=True
    latest_metric=db.scalar(select(FinancialMetric).where(FinancialMetric.company_id==company_id).order_by(FinancialMetric.calculated_at.desc(),FinancialMetric.id.desc()).limit(1))
    latest_market=latest_observation(db,company_id,date.today())
    latest_rule=db.scalar(select(ScoreRule).where(ScoreRule.sector_model==model).order_by(ScoreRule.id.desc()).limit(1))
    pending=(latest_metric is not None and latest_metric.calculated_at.replace(tzinfo=None)>record.evaluated_at.replace(tzinfo=None)) or (latest_market is not None and latest_market.id!=inputs.get('market_observation_id')) or (latest_rule is not None and latest_rule.id!=record.rule_id) or model!=record.sector_model
    details=[{'criterion_code':d.criterion_code,'metric_code':d.metric_code,'metric_value':d.metric_value,'weight':d.weight,'score':d.score,'explanation':d.explanation} for d in db.scalars(select(ScoreDetail).where(ScoreDetail.score_id==record.id).order_by(ScoreDetail.id))]
    peers=[]
    for peer in db.scalars(select(Company).where(Company.id!=company_id,Company.industry==company.industry)):
        # Only compare the same accounting date and rule version; unavailable values stay absent.
        score=db.scalar(select(HealthScore).where(HealthScore.company_id==peer.id,HealthScore.reference_date==record.reference_date,HealthScore.rule_id==record.rule_id).order_by(HealthScore.evaluated_at.desc(),HealthScore.id.desc()).limit(1))
        if score and score.score is not None and not score.stale and json.loads(score.inputs_json).get('market_source')!='cvm-capital+b3-close' and (date.today()-score.evaluated_at.date()).days<=7:
            peers.append({'company_id':peer.id,'name':peer.name,'score':score.score,'reference_date':score.reference_date,'evaluated_at':score.evaluated_at})
    history=[{'id':r.id,'reference_date':r.reference_date,'evaluated_at':r.evaluated_at,'score':None if json.loads(r.inputs_json).get('market_source')=='cvm-capital+b3-close' else r.score,'classification':'Não avaliado' if json.loads(r.inputs_json).get('market_source')=='cvm-capital+b3-close' else r.classification,'model_version':r.model_version,'stale':r.stale or json.loads(r.inputs_json).get('market_source')=='cvm-capital+b3-close'} for r in records]
    rule=db.get(ScoreRule,record.rule_id)
    missing=json.loads(record.missing_json)
    if stale and 'Dados atuais desatualizados' not in missing:missing.append('Dados atuais desatualizados')
    coverage=inputs.get('coverage')
    partial=record.score is not None and bool(json.loads(record.missing_json))
    return exact_json({'company_id':company_id,'id':record.id,'sector_model':record.sector_model,'score':None if stale else record.score,'classification':'Não avaliado' if stale else record.classification,'recorded_score':record.score,'pending':pending,'partial':partial,'coverage':coverage,'reference_date':record.reference_date,'evaluated_at':record.evaluated_at,'model_version':record.model_version,'stale':stale,'details':details,'alerts':json.loads(record.alerts_json),'missing':missing,'inputs':inputs,'rules':json.loads(rule.rules_json),'history':history,'peers':peers,'comparison_scope':'Empresas cadastradas da mesma indústria B3, data-base e regra; amostra parcial, não representa o setor inteiro'})

@app.post('/api/v1/analysis/recalculate', dependencies=private)
def recalculate_analysis(db: DB):
    from .services.indicators import recalculate
    from .services.scoring.engine import evaluate_company
    from .models import now
    from .services.locking import pipeline_lock
    with pipeline_lock(db) as acquired:
        if not acquired:raise HTTPException(409,'Sincronização em execução. Aguarde a conclusão para recalcular.')
        for previous in db.scalars(select(Job).where(Job.job_type=='manual_analysis',Job.status=='running')):
            previous.status='interrupted';previous.finished_at=now();previous.error_message='Processo anterior interrompido; recálculo local retomado sob bloqueio exclusivo.'
        db.commit()
        job=Job(job_type='manual_analysis');db.add(job);db.commit();job_id=job.id
        errors=[];count=0
        companies=list(db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()))
        for company in companies:
            try:
                recalculate(db,company.id)
                if evaluate_company(db,company.id):count+=1
            except Exception as exc:
                db.rollback();errors.append(f'Empresa {company.id}: {type(exc).__name__}')
        job=db.get(Job,job_id);job.status='partial' if errors else 'success';job.finished_at=now();job.error_message='\n'.join(errors) or None;db.commit()
        return {'companies_evaluated':count,'errors':errors,'note':'Recalculado apenas com dados locais; não altera o limite diário de consultas externas.'}

@app.get('/api/v1/companies/{company_id}/prudential', dependencies=private)
def company_prudential(company_id: int, db: DB):
    from .models import PrudentialObservation
    if not db.get(Company,company_id):raise HTTPException(404,'Empresa não encontrada')
    return [{'id':r.id,'period_end':r.period_end,'institution_code':r.institution_code,'institution_name':r.institution_name,'scope':r.scope,'source_url':r.source_url,'content_hash':r.content_hash,'ingested_at':r.ingested_at,'provenance':json.loads(r.raw_json)} for r in db.scalars(select(PrudentialObservation).where(PrudentialObservation.company_id==company_id).order_by(PrudentialObservation.period_end.desc(),PrudentialObservation.ingested_at.desc()).limit(100))]

@app.get('/api/v1/portfolio/health', dependencies=private)
def portfolio_health(db: DB):
    result=[]
    companies=list(db.scalars(select(Company).join(Asset).join(Position,Position.asset_id==Asset.id).distinct()))
    for company in companies:
        response=company_health(company.id,db)
        data=json.loads(response.body) if isinstance(response,JSONResponse) else response
        tickers=list(db.scalars(select(Asset.ticker).join(Position,Position.asset_id==Asset.id).where(Asset.company_id==company.id)))
        result.append({'company_id':company.id,'tickers':tickers,'name':company.name,'score':data['score'],'classification':data['classification'],'reference_date':data['reference_date'],'stale':data['stale'],'pending':data.get('pending',False),'partial':data.get('partial',False),'alerts':data['alerts'],'missing':data['missing']})
    return result

@app.get('/api/v1/portfolio/snapshots', dependencies=private)
def portfolio_snapshots(db: DB):
    from .models import PortfolioSnapshot
    return exact_json([{'id':r.id,'snapshot_date':r.snapshot_date,'captured_at':r.captured_at,'invested':r.invested,'market_value':r.market_value,'unrealized_gain':r.unrealized_gain,'complete':r.complete,'positions':json.loads(r.positions_json),'content_hash':r.content_hash} for r in db.scalars(select(PortfolioSnapshot).order_by(PortfolioSnapshot.snapshot_date.desc()).limit(365))])

@app.get('/api/v1/operations', dependencies=private)
def operations(db: DB):
    from .models import BackupArtifact,IntegrityCheck
    backups=[{'backup_date':r.backup_date,'created_at':r.created_at,'filename':r.filename,'sha256':r.sha256,'size_bytes':r.size_bytes,'uploaded':r.uploaded,'destination_host':r.destination_host,'restore_verified_at':r.restore_verified_at} for r in db.scalars(select(BackupArtifact).order_by(BackupArtifact.backup_date.desc()).limit(30))]
    integrity=[{'check_date':r.check_date,'checked_at':r.checked_at,'status':r.status,'details':json.loads(r.details_json)} for r in db.scalars(select(IntegrityCheck).order_by(IntegrityCheck.check_date.desc()).limit(30))]
    return {'backups':backups,'integrity':integrity,'offsite_configured':bool(os.environ.get('BACKUP_OFFSITE_CONFIGURED')),'note':'O arquivo cifrado e a chave devem ser guardados separadamente. uploaded indica aceite HTTP do destino; restore_verified_at confirma restauração real em banco temporário.'}

@app.get('/api/v1/companies/{company_id}/benchmark', dependencies=private)
def company_benchmark(company_id: int, db: DB):
    from .models import SectorBenchmark,HealthScore
    from .services.benchmark import SCOPE
    if not db.get(Company,company_id):raise HTTPException(404,'Empresa não encontrada')
    score=db.scalar(select(HealthScore).where(HealthScore.company_id==company_id).order_by(HealthScore.evaluated_at.desc(),HealthScore.id.desc()).limit(1))
    query=select(SectorBenchmark).where(SectorBenchmark.company_id==company_id)
    if score:query=query.where(SectorBenchmark.reference_date==score.reference_date)
    record=db.scalar(query.order_by(SectorBenchmark.calculated_at.desc(),SectorBenchmark.id.desc()).limit(1))
    if not record:return {'available':False,'scope':SCOPE,'metrics':[],'note':'Comparação aguarda a atualização diária da coorte ou dados contábeis na mesma data-base.'}
    return {'available':True,'id':record.id,'sector':record.sector,'reference_date':record.reference_date,'calculated_at':record.calculated_at,'calculation_version':record.calculation_version,'stale':(date.today()-record.reference_date).days>180 or (date.today()-record.calculated_at.date()).days>7,**json.loads(record.summary_json)}

@app.get('/api/v1/benchmarks/{benchmark_id}/provenance', dependencies=private)
def benchmark_provenance(benchmark_id: int, db: DB, cvm_code: str):
    from .models import SectorBenchmark
    record=db.get(SectorBenchmark,benchmark_id)
    if not record:raise HTTPException(404,'Comparação não encontrada')
    payload=json.loads(record.provenance_json)
    member=payload['members'].get(cvm_code)
    if member is None:raise HTTPException(404,'Companhia fora da coorte desta comparação')
    return {key:value for key,value in payload.items() if key!='members'}|{'cvm_code':cvm_code,'member':member}


@app.get('/api/v1/portfolio/history', dependencies=private)
def portfolio_history(db: DB, days: int = 90):
    from .services.portfolio import history
    if not 7 <= days <= 3660:raise HTTPException(422,'Período inválido')
    return exact_json(history(db,days))

@app.get('/api/v1/tickers/search', dependencies=private)
def ticker_search(db: DB, q: str = ''):
    from sqlalchemy import or_,func as sqlfunc,case
    from .models import TickerCatalog
    from .services.market_data import catalog_stale,sync_catalog
    term=q.strip().upper()[:40]
    if len(term)<2:return []
    if catalog_stale(db):
        try:
            with httpx.Client(timeout=15,follow_redirects=True) as client:sync_catalog(db,client)
        except Exception:
            db.rollback()
    pattern=f'%{term}%'
    rows=db.scalars(select(TickerCatalog).where(or_(TickerCatalog.symbol.like(f'{term}%'),sqlfunc.upper(TickerCatalog.name).like(pattern))).order_by(case((TickerCatalog.symbol.like(f'{term}%'),0),else_=1),TickerCatalog.symbol).limit(12))
    return [{'symbol':r.symbol,'name':r.name,'sub_type':r.sub_type,'sector':r.sector,'logo_url':r.logo_url} for r in rows]

@app.get('/api/v1/assets/{ticker}/quote', dependencies=private)
def asset_quote(ticker: str, db: DB):
    from .models import AssetQuote
    from .services.portfolio import latest_close
    asset=db.scalar(select(Asset).where(Asset.ticker==ticker))
    if not asset:raise HTTPException(404,'Ativo não encontrado')
    quote=db.get(AssetQuote,asset.id)
    close=latest_close(db,asset.id,date.today())
    return exact_json({'ticker':ticker,'quote':None if quote is None else {k:getattr(quote,k) for k in ['price','change','change_percent','previous_close','day_high','day_low','week52_high','week52_low','volume','market_cap','quote_time','short_name','logo_url','fetched_at']},'close':None if close is None else {'date':close.price_date,'close':close.close,'source':close.source}})

@app.get('/api/v1/assets/{ticker}/dividends', dependencies=private)
def asset_dividends(ticker: str, db: DB):
    from .models import Dividend
    from .providers import brapi
    from .services.market_data import dividends_12m
    asset=db.scalar(select(Asset).where(Asset.ticker==ticker))
    if not asset:raise HTTPException(404,'Ativo não encontrado')
    rows=[{'label':d.label,'rate':d.rate,'ex_date':d.ex_date,'payment_date':d.payment_date,'related_to':d.related_to} for d in db.scalars(select(Dividend).where(Dividend.asset_id==asset.id).order_by(Dividend.ex_date.desc(),Dividend.id.desc()).limit(200))]
    available=brapi.plan()['dividends'] and 'dividends' not in brapi.blocked_features(db) and bool(brapi.token())
    return exact_json({'available':available,'per_share_12m':dividends_12m(db,asset.id),'items':rows,'note':None if available else 'Proventos exigem token brapi em plano Startup ou superior (BRAPI_PLAN). No plano gratuito, informe o preço teto manualmente.'})

@app.post('/api/v1/quotes/refresh', dependencies=private)
def refresh_quotes_now(db: DB):
    from .providers import brapi
    from .services.market_data import refresh_quotes,last_fetch
    from datetime import datetime,timedelta,timezone
    if not brapi.token():raise HTTPException(422,'Configure BRAPI_TOKEN no .env para atualizar cotações durante o pregão.')
    latest=last_fetch(db)
    if latest is not None:
        if latest.tzinfo is None:latest=latest.replace(tzinfo=timezone.utc)
        wait=timedelta(minutes=brapi.plan()['refresh_minutes'])-(datetime.now(timezone.utc)-latest)
        if wait>timedelta(0):
            minutes=max(1,int(wait.total_seconds()//60))
            raise HTTPException(429,f'Cotações já atualizadas há pouco. O plano {brapi.plan()["label"]} atualiza a cada {brapi.plan()["refresh_minutes"]} min; tente em {minutes} min.')
    with httpx.Client(timeout=30,follow_redirects=True) as client:
        updated,errors=refresh_quotes(db,client,manual=True)
    return {'updated':updated,'errors':errors,'budget':brapi.budget(db)}

JOB_LABELS={'ledger_register':'Cadastro de ações importadas','initial_sync':'Primeira coleta de novos ativos','manual_analysis':'Recálculo manual','daily_prices':'Fechamentos B3','daily_verificaacoes':'Preço teto (VerificaAções)','daily_snapshot':'Foto diária da carteira','daily_fundamentals':'Balanços CVM','daily_valuation':'Valuation','daily_indicators':'Indicadores','daily_prudential':'Dados bancários BCB','daily_scores':'Saúde financeira','daily_sector_benchmark':'Comparação setorial','daily_integrity':'Integridade','daily_backup':'Backup cifrado'}

@app.get('/api/v1/status', dependencies=private)
def system_status(db: DB):
    """One readable answer to: is my data fresh, and is anything wrong?"""
    from datetime import datetime,timedelta,timezone
    from zoneinfo import ZoneInfo
    from .providers import brapi
    from .services.market_data import last_fetch,refresh_interval,held_assets,market_open
    zone=ZoneInfo(os.environ.get('APP_TIMEZONE','America/Sao_Paulo'))
    current=datetime.now(zone)
    hour=int(os.environ.get('APP_SYNC_HOUR','23'))
    next_run=current.replace(hour=hour,minute=0,second=0,microsecond=0)
    if next_run<=current:next_run+=timedelta(days=1)
    pending=db.scalar(select(Job.id).where(Job.job_type=='initial_sync',Job.status.in_(['queued','running'])).limit(1)) is not None
    latest={}
    for job in db.scalars(select(Job).order_by(Job.id.desc()).limit(300)):
        latest.setdefault(job.job_type,job)
    stages=[{'job_type':name,'label':JOB_LABELS.get(name,name),'status':job.status,'finished_at':job.finished_at,'started_at':job.started_at,'problems':[line for line in (job.error_message or '').split('\n') if line][:20]} for name,job in latest.items()]
    stages.sort(key=lambda s:list(JOB_LABELS).index(s['job_type']) if s['job_type'] in JOB_LABELS else 99)
    assets=held_assets(db)
    token=bool(brapi.token())
    info=brapi.budget(db) if token else None
    record=brapi.usage_record(db) if token else None
    interval=refresh_interval(db,len(assets)) if token and assets else None
    fetched=last_fetch(db)
    db.commit()
    plan=brapi.plan()
    return exact_json({'now':current,'next_daily_sync':next_run,'initial_sync_pending':pending,'market_open':market_open(current),
        'brapi':{'token_configured':token,'plan':brapi.plan_name(),'plan_label':plan['label'],'refresh_minutes':plan['refresh_minutes'],'history_range':plan['history_range'],'dividends':plan['dividends'] and not (record and 'dividends' in json.loads(record.blocked_features_json or '[]')),'budget':info,'last_error':record.last_error if record else None,'auto_refresh_minutes':interval,'last_quote_at':fetched},
        'stages':stages,'problems':sum(1 for s in stages if s['status'] in ('error','partial'))})

COMPARE_HISTORY=['revenue_ttm','net_income_ttm','roe','roic','net_margin','net_debt_ebitda','fcf_margin','revenue_growth','income_growth']

@app.get('/api/v1/compare', dependencies=private)
def compare(db: DB, tickers: str):
    """Side-by-side data for 2-4 held assets, in one request."""
    from .services.portfolio import summary
    from .services.fundamental_view import fundamental_view
    from .services.scoring.engine import latest_metrics
    from .models import AssetQuote
    requested=[t.strip().upper() for t in tickers.split(',') if t.strip()]
    requested=list(dict.fromkeys(requested))
    if not 2<=len(requested)<=4:raise HTTPException(422,'Escolha de 2 a 4 ativos para comparar')
    rows={row['ticker']:row for row in summary(db)['positions']}
    items=[]
    for ticker in requested:
        asset=db.scalar(select(Asset).where(Asset.ticker==ticker))
        if asset is None or ticker not in rows:raise HTTPException(404,f'{ticker} não está na carteira')
        company=db.get(Company,asset.company_id)
        view=fundamental_view(db,ticker)
        response=company_health(company.id,db)
        health=json.loads(response.body) if isinstance(response,JSONResponse) else response
        closes={}
        for price in db.scalars(select(Price).where(Price.asset_id==asset.id,Price.price_date>=date.today().replace(year=date.today().year-1)).order_by(Price.price_date)):
            if price.price_date not in closes or price.source=='b3-cotahist':closes[price.price_date]=price.close
        metrics=latest_metrics(db,company.id)
        history={code:[] for code in COMPARE_HISTORY}
        for (period,code),metric in sorted(metrics.items()):
            if code in history and metric.quality=='valid' and metric.value is not None:history[code].append({'date':period,'value':metric.value})
        quote=db.get(AssetQuote,asset.id)
        items.append({'ticker':ticker,'company':company.name,'sector':company.sector,'logo_url':quote.logo_url if quote else None,
            'position':rows[ticker],'indicators':view['items'],'reference_date':view['reference_date'],
            'fair_price':{'graham':(view['graham'] or {}).get('graham') or ((view['external'] or {}).get('values') or {}).get('graham'),
                          'bazin':(view['manual_bazin'] or {}).get('value') or (view['dividends'] or {}).get('bazin') or ((view['external'] or {}).get('values') or {}).get('bazin')},
            'health':{'score':health.get('score'),'classification':health.get('classification'),'partial':health.get('partial',False)},
            'prices':[{'date':d,'close':c} for d,c in sorted(closes.items())],'history':history})
    return exact_json({'items':items})


LEDGER_TICKER = r'^[A-Z][A-Z0-9]{3}([3-8]|11)$'

class ExtratoInput(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1, max_length=MAX_BYTES * 4 // 3 + 8)
    confirm: bool = False

class TradeInput(BaseModel):
    ticker: str = Field(pattern=LEDGER_TICKER)
    trade_date: date
    side: Literal['buy', 'sell']
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=8)
    price: Decimal = Field(ge=0, max_digits=20, decimal_places=8)
    fees: Decimal = Field(default=Decimal(0), ge=0, max_digits=20, decimal_places=8)

class EventInput(BaseModel):
    ticker: str = Field(pattern=LEDGER_TICKER)
    event_date: date
    kind: Literal['opening', 'split', 'bonus', 'rename']
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=8)
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=8)
    factor: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=8)
    target_ticker: str | None = Field(default=None, pattern=LEDGER_TICKER)
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode='after')
    def required_fields(self):
        if self.kind in ('opening', 'bonus') and (self.quantity is None or self.unit_cost is None):
            raise ValueError('Informe quantidade e custo por ação')
        if self.kind == 'split' and self.factor is None:
            raise ValueError('Informe o fator')
        if self.kind == 'rename':
            if self.target_ticker is None or self.target_ticker == self.ticker:
                raise ValueError('Informe o novo código')
            self.factor = self.factor or Decimal(1)
        return self

def past_day(value):
    if value > date.today():
        raise HTTPException(422, 'A data não pode estar no futuro')

def save_ledger(db):
    """Reconcile and commit in one transaction, so positions never disagree with the ledger."""
    try:
        ledger.changed(db)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Os dados mudaram durante a operação. Tente novamente.')

@app.get('/api/v1/ledger', dependencies=private)
def ledger_overview(db: DB):
    return exact_json(ledger.overview(db))

@app.get('/api/v1/ledger/trades', dependencies=private)
def ledger_trades(db: DB, ticker: str = '', limit: int = 200, offset: int = 0):
    if not 1 <= limit <= 500 or offset < 0:
        raise HTTPException(422, 'Paginação inválida')
    query = select(Trade).order_by(Trade.trade_date.desc(), Trade.id.desc())
    if ticker:
        query = query.where(Trade.ticker == ticker.upper())
    rows = list(db.scalars(query.limit(limit + 1).offset(offset)))
    fields = ['id', 'ticker', 'trade_date', 'side', 'quantity', 'price', 'fees', 'institution', 'source']
    return exact_json({'items': [{f: getattr(t, f) for f in fields} for t in rows[:limit]], 'more': len(rows) > limit})

@app.post('/api/v1/ledger/import', dependencies=private)
def ledger_import(data: ExtratoInput, db: DB):
    """Preview by default: the same code runs and is rolled back, so it shows exactly what would change."""
    try:
        content = base64.b64decode(data.content_base64, validate=True)
        result = ledger.import_b3(db, data.filename, content)
        if data.confirm:
            db.commit()
        else:
            db.rollback()
    except binascii.Error:
        raise HTTPException(422, 'Arquivo inválido')
    except ExtratoError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Os dados mudaram durante a importação. Tente novamente.')
    return exact_json({**result, 'confirmed': data.confirm})

@app.delete('/api/v1/ledger/imports/{import_id}', dependencies=private, status_code=204)
def ledger_undo_import(import_id: int, db: DB):
    try:
        ledger.undo_import(db, import_id)
    except ledger.LedgerError as exc:
        raise HTTPException(404, str(exc))
    db.commit()

@app.post('/api/v1/ledger/trades', dependencies=private, status_code=201)
def ledger_add_trade(data: TradeInput, db: DB):
    past_day(data.trade_date)
    trade = Trade(**data.model_dump(), source='manual', external_id='manual-' + uuid.uuid4().hex)
    db.add(trade)
    save_ledger(db)
    return {'id': trade.id}

@app.delete('/api/v1/ledger/trades/{trade_id}', dependencies=private, status_code=204)
def ledger_delete_trade(trade_id: int, db: DB):
    trade = db.get(Trade, trade_id)
    if trade is None:
        raise HTTPException(404, 'Operação não encontrada')
    if trade.source != 'manual':
        raise HTTPException(409, 'Operação importada. Desfaça a importação para removê-la.')
    db.delete(trade)
    save_ledger(db)

@app.post('/api/v1/ledger/events', dependencies=private, status_code=201)
def ledger_add_event(data: EventInput, db: DB):
    past_day(data.event_date)
    event = LedgerEvent(**data.model_dump())
    db.add(event)
    save_ledger(db)
    return {'id': event.id}

@app.delete('/api/v1/ledger/events/{event_id}', dependencies=private, status_code=204)
def ledger_delete_event(event_id: int, db: DB):
    event = db.get(LedgerEvent, event_id)
    if event is None:
        raise HTTPException(404, 'Lançamento não encontrado')
    db.delete(event)
    save_ledger(db)

@app.post('/api/v1/ledger/adopt/{ticker}', dependencies=private, status_code=204)
def ledger_adopt(ticker: str, db: DB):
    try:
        ledger.adopt(db, ticker.upper())
    except ledger.LedgerError as exc:
        raise HTTPException(409, str(exc))
    db.commit()

@app.post('/api/v1/ledger/retry', dependencies=private, status_code=204)
def ledger_retry(db: DB):
    save_ledger(db)
