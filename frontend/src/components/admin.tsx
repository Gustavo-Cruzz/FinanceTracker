'use client';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import type {Status} from '../lib/types';
import {dateTimeBR, relativeTime} from '../lib/format';
import OperationsPanel from './operations-panel';
import RulesEditor from './rules-editor';

type Sources = {schedule: string; free_plan_note: string; sources: {name: string; purpose: string; url: string; token_configured?: boolean}[]};
const STATUS: Record<string, string> = {success: 'OK', partial: 'Com avisos', error: 'Falhou', running: 'Em andamento', queued: 'Na fila', interrupted: 'Interrompida'};

function BrapiCard({status}: {status: Status}) {
  const b = status.brapi;
  if (!b.token_configured) {
    return (
      <section className="setup-card">
        <h2>Cotações em tempo quase real (brapi)</h2>
        <p>Sem token, a carteira usa só o fechamento oficial da B3, atualizado à noite. Com um <b>token gratuito</b> da brapi você ganha:</p>
        <ul>
          <li>cotação durante o pregão (atraso de cerca de 30 min no plano gratuito) e a variação do dia;</li>
          <li>gráficos com 3 meses de histórico desde o primeiro dia;</li>
          <li>valor de mercado, que libera P/L, P/VP, EV/EBITDA e a nota completa de saúde.</li>
        </ul>
        <ol>
          <li>Crie uma conta em <a href="https://brapi.dev/dashboard" target="_blank" rel="noreferrer">brapi.dev</a> e copie o token.</li>
          <li>No arquivo <code>.env</code>, preencha <code>BRAPI_TOKEN=</code> com ele. Se assinar um plano pago, informe também <code>BRAPI_PLAN=startup</code>, <code>pro</code> ou <code>business</code>.</li>
          <li>Execute <code>docker compose up -d</code>.</li>
        </ol>
      </section>
    );
  }
  const budget = b.budget;
  const used = budget ? (budget.used / budget.limit) * 100 : 0;
  return (
    <section>
      <h2>brapi · plano {b.plan_label}</h2>
      <div className="stat-row">
        <div><span>Requisições em {budget?.period}</span><strong>{budget?.used.toLocaleString('pt-BR')} de {budget?.limit.toLocaleString('pt-BR')}</strong></div>
        <div><span>Atualização automática</span><strong>{b.auto_refresh_minutes ? `a cada ${b.auto_refresh_minutes} min no pregão` : 'Pausada (cota diária)'}</strong></div>
        <div><span>Última cotação</span><strong>{relativeTime(b.last_quote_at)}</strong></div>
        <div><span>Histórico / proventos</span><strong>{b.history_range === '10y' ? '10 anos' : b.history_range === '1y' ? '1 ano' : '3 meses'} · {b.dividends ? 'proventos sim' : 'sem proventos'}</strong></div>
      </div>
      <div className="quota" aria-label={`Cota usada: ${used.toFixed(0)}%`}><span style={{width: `${Math.min(100, used)}%`}} className={used > 85 ? 'high' : ''} /></div>
      <p className="muted">10% da cota mensal fica reservada para ações manuais (cadastrar ação, atualizar cotações). O intervalo automático se ajusta para a cota durar até o fim do mês.</p>
      {b.last_error ? <p className="warn-text">Último aviso da brapi: {b.last_error}</p> : null}
    </section>
  );
}

export default function Admin({api, status, onReloadStatus}: {api: Api; status: Status | null; onReloadStatus: () => void}) {
  const sources = useResource<Sources>(api, 'sources');
  return (
    <>
      {status ? <BrapiCard status={status} /> : null}
      <section className="table">
        <div className="section-heading">
          <div>
            <h2>Sincronização diária</h2>
            <p className="muted">Próxima execução: {dateTimeBR(status?.next_daily_sync)}. {sources.data?.schedule}</p>
          </div>
          <button type="button" onClick={onReloadStatus}>Atualizar</button>
        </div>
        {status?.initial_sync_pending ? <p className="hint">Há ativos novos aguardando a primeira coleta. O worker processa a fila em até um minuto; balanços da CVM podem levar alguns minutos.</p> : null}
        <table>
          <thead><tr><th>Etapa</th><th>Situação</th><th>Concluída</th><th>Detalhes</th></tr></thead>
          <tbody>
            {(status?.stages ?? []).map(stage => (
              <tr key={stage.job_type}>
                <td>{stage.label}</td>
                <td><span className={`status-pill ${stage.status}`}>{STATUS[stage.status] ?? stage.status}</span></td>
                <td>{stage.finished_at ? relativeTime(stage.finished_at) : '—'}</td>
                <td className="explanation-cell">
                  {stage.problems.length ? (
                    <details>
                      <summary>{stage.problems.length} aviso(s)</summary>
                      <ul>{stage.problems.map((p, i) => <li key={i}>{p}</li>)}</ul>
                    </details>
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {status && !status.stages.length ? <p className="muted">Nenhuma execução registrada ainda.</p> : null}
      </section>
      <section>
        <h2>Fontes de dados</h2>
        {(sources.data?.sources ?? []).map(source => (
          <p key={source.name}>
            <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a>: {source.purpose}
            {source.token_configured !== undefined ? ` · Token ${source.token_configured ? 'configurado' : 'não configurado'}` : ''}
          </p>
        ))}
        <p className="muted">{sources.data?.free_plan_note}</p>
      </section>
      <OperationsPanel api={api} />
      <RulesEditor api={api} />
    </>
  );
}
