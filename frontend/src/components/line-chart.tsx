'use client';
import {useId, useRef, useState} from 'react';
import {dateBR} from '../lib/format';

export type Series = {label: string; values: (number | null)[]; color: string; dashed?: boolean; area?: boolean};

const W = 800;
const H = 240;
const PAD = {top: 16, right: 12, bottom: 26, left: 12};

/** Responsive SVG line chart with a hover/touch crosshair and tooltip. */
export default function LineChart({dates, series, format, height = 240, label}: {dates: string[]; series: Series[]; format: (value: number) => string; height?: number; label: string}) {
  const [hover, setHover] = useState<number | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  const gradient = useId();
  const all = series.flatMap(s => s.values.filter((v): v is number => v !== null));
  if (dates.length < 2 || !all.length) return null;
  let min = Math.min(...all);
  let max = Math.max(...all);
  const margin = (max - min) * 0.08 || Math.abs(max) * 0.05 || 1;
  min -= margin;
  max += margin;
  const x = (i: number) => PAD.left + (i / (dates.length - 1)) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + (1 - (v - min) / (max - min)) * (H - PAD.top - PAD.bottom);
  const path = (values: (number | null)[]) => {
    let d = '';
    let pen = false;
    values.forEach((v, i) => {
      if (v === null) {
        pen = false;
        return;
      }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  };
  function move(clientX: number) {
    const box = svg.current?.getBoundingClientRect();
    if (!box) return;
    const ratio = (clientX - box.left) / box.width;
    const position = (ratio * W - PAD.left) / (W - PAD.left - PAD.right);
    setHover(Math.max(0, Math.min(dates.length - 1, Math.round(position * (dates.length - 1)))));
  }
  const ticks = [0, Math.floor((dates.length - 1) / 2), dates.length - 1];
  const first = series[0];
  return (
    <figure className="line-chart">
      <div className="chart-frame" style={{height}}>
        <svg
          ref={svg}
          viewBox={`0 0 ${W} ${H}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={label}
          onMouseMove={e => move(e.clientX)}
          onMouseLeave={() => setHover(null)}
          onTouchStart={e => move(e.touches[0].clientX)}
          onTouchMove={e => move(e.touches[0].clientX)}
          onTouchEnd={() => setHover(null)}
        >
          <defs>
            <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={first.color} stopOpacity=".22" />
              <stop offset="100%" stopColor={first.color} stopOpacity="0" />
            </linearGradient>
          </defs>
          {[0.25, 0.5, 0.75].map(f => (
            <line key={f} x1={PAD.left} x2={W - PAD.right} y1={PAD.top + f * (H - PAD.top - PAD.bottom)} y2={PAD.top + f * (H - PAD.top - PAD.bottom)} className="grid" />
          ))}
          {series.map((s, index) =>
            s.area ? (
              <path key={'a' + index} d={`${path(s.values)}L${x(s.values.length - 1)},${H - PAD.bottom}L${x(s.values.findIndex(v => v !== null))},${H - PAD.bottom}Z`} fill={`url(#${gradient})`} />
            ) : null,
          )}
          {series.map(s => (
            <path key={s.label} d={path(s.values)} fill="none" stroke={s.color} strokeWidth={s.dashed ? 1.6 : 2.6} strokeDasharray={s.dashed ? '6 5' : undefined} vectorEffect="non-scaling-stroke" />
          ))}
          {hover !== null ? <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={H - PAD.bottom} className="crosshair" /> : null}
        </svg>
        {hover !== null ? (
          <div className="chart-tooltip" style={{left: `${(x(hover) / W) * 100}%`}}>
            <strong>{dateBR(dates[hover])}</strong>
            {series.map(s => (s.values[hover] !== null ? <span key={s.label}><i style={{background: s.color}} />{s.label}: {format(s.values[hover] as number)}</span> : null))}
          </div>
        ) : null}
      </div>
      <figcaption>
        {ticks.map((t, i) => <span key={i}>{dateBR(dates[t])}</span>)}
      </figcaption>
      {series.length > 1 ? (
        <div className="chart-legend">
          {series.map(s => <span key={s.label}><i style={{background: s.color}} className={s.dashed ? 'dashed' : ''} />{s.label}</span>)}
        </div>
      ) : null}
    </figure>
  );
}
