'use client';
type Snapshot={id:number;snapshot_date:string;market_value:string|null;complete:boolean};
const currency=(v:number)=>v.toLocaleString('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:0});
export default function PortfolioChart({snapshots}:{snapshots:Snapshot[]}){
 const rows=[...snapshots].filter(s=>s.complete&&s.market_value!==null).sort((a,b)=>a.snapshot_date.localeCompare(b.snapshot_date)).slice(-30);
 if(rows.length<2)return <div className="chart-empty"><div className="chart-empty-icon" aria-hidden="true">⌁</div><strong>Seu histórico começa aqui</strong><p>O gráfico aparece após duas capturas diárias completas da carteira.</p></div>;
 const values=rows.map(r=>Number(r.market_value));const min=Math.min(...values),max=Math.max(...values),span=max-min||1;
 const points=values.map((v,i)=>({x:12+i/(values.length-1)*776,y:165-(v-min)/span*125}));
 const line=points.map(p=>`${p.x},${p.y}`).join(' ');const area=`12,185 ${line} 788,185`;
 return <figure className="portfolio-chart"><svg viewBox="0 0 800 205" role="img" aria-label={`Patrimônio de ${rows[0].snapshot_date} a ${rows.at(-1)?.snapshot_date}: de ${currency(values[0])} a ${currency(values.at(-1)!)}`} preserveAspectRatio="none"><defs><linearGradient id="area-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#43b5ac" stopOpacity=".24"/><stop offset="100%" stopColor="#43b5ac" stopOpacity="0"/></linearGradient></defs><path d="M12 40H788 M12 112H788 M12 185H788" stroke="#e4ecee" strokeDasharray="4 5"/><polygon points={area} fill="url(#area-fill)"/><polyline points={line} fill="none" stroke="#16877e" strokeWidth="3" vectorEffect="non-scaling-stroke"/><circle cx={points.at(-1)!.x} cy={points.at(-1)!.y} r="5" fill="#16877e"/></svg><figcaption><span>{new Date(rows[0].snapshot_date+'T12:00:00').toLocaleDateString('pt-BR')}</span><span>{new Date(rows.at(-1)!.snapshot_date+'T12:00:00').toLocaleDateString('pt-BR')}</span></figcaption><small>Capturas da carteira; alterações de posição afetam os valores. Não representa rentabilidade histórica.</small></figure>;
}
