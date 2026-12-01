import os
import json
import secrets
import httpx
from decimal import Decimal
from datetime import date
from typing import Annotated
from fastapi import Depends, FastAPI, HTTPException, status, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .database import session
from .models import Asset, Company, Position, Price, Job, FinancialReport, FinancialFact, FinancialMetric, ManualBazin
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
    ticker: str = Field(pattern=r'^[A-Z][A-Z0-9]{3}[3-8]$')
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
    position = Position(asset_id=asset.id, quantity=data.quantity, average_price=data.average_price)
    db.add(position)
    db.add(Job(job_type='initial_sync', status='queued'))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Ativo já cadastrado. Edite a posição existente.')
    return exact_json({'id': position.id, **data.model_dump()}, 201)

@app.patch('/api/v1/positions/{position_id}', dependencies=private)
def edit_position(position_id: int, data: PositionEdit, db: DB):
    position = db.get(Position, position_id)
    if not position:
        raise HTTPException(404, 'Posição não encontrada')
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is None:
            raise HTTPException(422, 'Quantidade e preço não podem ser nulos')
        setattr(position, field, value)
    db.commit()
    return exact_json({'id': position.id, 'quantity': position.quantity, 'average_price': position.average_price})

@app.delete('/api/v1/positions/{position_id}', dependencies=private, status_code=204)
def delete_position(position_id: int, db: DB):
    position = db.get(Position, position_id)
    if not position:
        raise HTTPException(404, 'Posição não encontrada')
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
                       {'name':'brapi v2','purpose':'Complemento opcional de capitalização, somente ativos da carteira; token habilita consultas dentro de seu plano','url':'https://brapi.dev/docs/acoes/cotacao','token_configured':bool(os.environ.get('BRAPI_TOKEN'))}],
            'free_plan_note':'Fechamentos B3, dados CVM e BCB não exigem token. Capitalização usa brapi; a composição CVM não informa a escala de ações no CSV e não é usada para estimá-la. A brapi é opcional e seus limites são respeitados; nenhum plano pago é contratado.'}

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
    if not market_date or (date.today()-date.fromisoformat(market_date)).days>7:stale=True
    latest_metric=db.scalar(select(FinancialMetric).where(FinancialMetric.company_id==company_id).order_by(FinancialMetric.calculated_at.desc(),FinancialMetric.id.desc()).limit(1))
    latest_market=latest_observation(db,company_id,date.today())
    latest_rule=db.scalar(select(ScoreRule).where(ScoreRule.sector_model==model).order_by(ScoreRule.id.desc()).limit(1))
    pending=(latest_metric is not None and latest_metric.calculated_at.replace(tzinfo=None)>record.evaluated_at.replace(tzinfo=None)) or (latest_market is not None and latest_market.id!=inputs.get('market_observation_id')) or (latest_rule is not None and latest_rule.id!=record.rule_id) or model!=record.sector_model
    stale=stale or pending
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
    if pending:missing.append('Novos dados ou nova regra aguardam recálculo')
    elif stale and 'Dados atuais desatualizados' not in missing:missing.append('Dados atuais desatualizados')
    return exact_json({'company_id':company_id,'id':record.id,'sector_model':record.sector_model,'score':None if stale else record.score,'classification':'Não avaliado' if stale else record.classification,'recorded_score':record.score,'reference_date':record.reference_date,'evaluated_at':record.evaluated_at,'model_version':record.model_version,'stale':stale,'details':details,'alerts':json.loads(record.alerts_json),'missing':missing,'inputs':inputs,'rules':json.loads(rule.rules_json),'history':history,'peers':peers,'comparison_scope':'Empresas cadastradas da mesma indústria B3, data-base e regra; amostra parcial, não representa o setor inteiro'})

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
        result.append({'company_id':company.id,'tickers':tickers,'name':company.name,'score':data['score'],'classification':data['classification'],'reference_date':data['reference_date'],'stale':data['stale'],'alerts':data['alerts'],'missing':data['missing']})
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
