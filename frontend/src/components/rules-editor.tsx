'use client';
import {useEffect, useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';

type Criterion = {code: string; metric_code: string; label: string; dimension: string; weight: string; points: [string, string][]};
type Rule = {sector_model: string; model_version: string; rules: {description: string; criteria: Criterion[]}};
const LABELS: Record<string, string> = {industrial: 'Indústria, comércio e serviços', banking: 'Bancos', utilities: 'Energia e saneamento'};

export default function RulesEditor({api}: {api: Api}) {
  const {data: records, error: loadError, setData} = useResource<Rule[]>(api, 'score-rules');
  const [model, setModel] = useState('industrial');
  const [weights, setWeights] = useState<Record<string, string>>({});
  const [version, setVersion] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const active = records?.find(r => r.sector_model === model);
  useEffect(() => {
    if (active) {
      setWeights(Object.fromEntries(active.rules.criteria.map(c => [c.code, String(Number((Number(c.weight) * 100).toFixed(4)))])));
      setVersion('');
    }
  }, [active]);
  const units = (value: string) => Math.round(Number(value) * 10000);
  const total = Object.values(weights).reduce((sum, value) => sum + units(value), 0);
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!active) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      if (total !== 1000000) throw new Error('A soma dos pesos deve ser 100%.');
      const body = {sector_model: model, model_version: version.trim(), description: active.rules.description, criteria: active.rules.criteria.map(c => ({...c, weight: (units(weights[c.code]) / 1000000).toFixed(6)}))};
      await api('score-rules', {method: 'POST', body});
      setData(rows => [{sector_model: model, model_version: body.model_version, rules: {description: body.description, criteria: body.criteria}}, ...(rows ?? [])]);
      setMessage('Nova versão publicada. Use "Recalcular agora" na saúde de uma empresa para aplicá-la; avaliações anteriores ficam preservadas.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <details>
        <summary><h2 className="inline">Pesos da nota de saúde (avançado)</h2></summary>
        <p className="muted">Os pesos e faixas são preliminares. Alterar os pesos cria uma nova versão da regra sem apagar notas anteriores.</p>
        {loadError ? <p className="error">{loadError}</p> : null}
        <label>
          Modelo
          <select value={model} onChange={e => setModel(e.target.value)}>
            {Object.entries(LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        {active ? (
          <form onSubmit={save}>
            <p>Versão atual: {active.model_version}</p>
            <div className="table">
              <table>
                <thead><tr><th>Dimensão</th><th>Critério</th><th>Peso (%)</th><th>Faixas: valor → nota</th></tr></thead>
                <tbody>
                  {active.rules.criteria.map(c => (
                    <tr key={c.code}>
                      <td>{c.dimension}</td>
                      <td>{c.label}</td>
                      <td><input aria-label={`Peso de ${c.label}`} type="number" min="0.0001" max="100" step="0.0001" value={weights[c.code] ?? ''} onChange={e => setWeights(current => ({...current, [c.code]: e.target.value}))} required /></td>
                      <td className="explanation-cell">{c.points.map(([value, score]) => `${value} → ${score}`).join('; ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className={total === 1000000 ? '' : 'warn-text'}>Total: {(total / 10000).toLocaleString('pt-BR', {maximumFractionDigits: 4})}%</p>
            <label>
              Nome da nova versão
              <input value={version} onChange={e => setVersion(e.target.value)} maxLength={40} placeholder="minha-regra-v2" required />
            </label>
            <button disabled={busy || total !== 1000000} type="submit" className="primary">{busy ? 'Publicando…' : 'Publicar nova versão'}</button>
          </form>
        ) : (
          <p>Carregando regras…</p>
        )}
        {message ? <p role="status" className="success">{message}</p> : null}
        {error ? <p className="error" role="alert">{error}</p> : null}
      </details>
    </section>
  );
}
