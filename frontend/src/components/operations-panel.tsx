'use client';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import {dateBR, dateTimeBR} from '../lib/format';

type Operations = {
  offsite_configured: boolean;
  note: string;
  backups: {backup_date: string; created_at: string; filename: string; sha256: string; size_bytes: number; uploaded: boolean; destination_host: string | null; restore_verified_at: string | null}[];
  integrity: {check_date: string; checked_at: string; status: string; details: {counts: Record<string, number>; issues: string[]; checks: string}}[];
};

export default function OperationsPanel({api}: {api: Api}) {
  const {data, error} = useResource<Operations>(api, 'operations');
  if (error) return <p className="error" role="alert">{error}</p>;
  if (!data) return <section><p>Consultando backups…</p></section>;
  const latest = data.backups[0];
  const check = data.integrity[0];
  return (
    <section className="table">
      <h2>Backups e integridade</h2>
      <div className="stat-row">
        <div><span>Último backup cifrado</span><strong>{latest ? dateBR(latest.backup_date) : 'Nenhum ainda'}</strong></div>
        <div><span>Cópia externa</span><strong>{data.offsite_configured ? (latest?.uploaded ? `Enviada para ${latest.destination_host}` : 'Configurada, sem envio confirmado') : 'Não configurada'}</strong></div>
        <div><span>Última verificação de integridade</span><strong className={check && check.status !== 'ok' ? 'down' : ''}>{check ? (check.status === 'ok' ? `OK em ${dateBR(check.check_date)}` : `Problemas em ${dateBR(check.check_date)}`) : '—'}</strong></div>
      </div>
      {check?.details.issues.length ? <ul className="warn-text">{check.details.issues.map((issue, i) => <li key={i}>{issue}</li>)}</ul> : null}
      {!data.offsite_configured ? <p className="hint">Os backups ficam só neste computador. Para proteger contra perda do disco, configure BACKUP_UPLOAD_URL_TEMPLATE (veja docs/OPERATIONS.md).</p> : null}
      <details>
        <summary>Todos os backups ({data.backups.length})</summary>
        <p className="muted">{data.note}</p>
        <table>
          <thead><tr><th>Data</th><th>Arquivo</th><th className="num">Tamanho</th><th>Cópia externa</th><th>Restauração testada</th></tr></thead>
          <tbody>
            {data.backups.map(row => (
              <tr key={row.backup_date}>
                <td>{dateTimeBR(row.created_at)}</td>
                <td>{row.filename}<small title={row.sha256}>SHA-256 {row.sha256.slice(0, 16)}…</small></td>
                <td className="num">{(row.size_bytes / 1024).toLocaleString('pt-BR', {maximumFractionDigits: 1})} KB</td>
                <td>{row.uploaded ? `Enviado (${row.destination_host})` : '—'}</td>
                <td>{dateTimeBR(row.restore_verified_at, 'Não')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}
