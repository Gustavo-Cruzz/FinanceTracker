'use client';

export type Bar = {label: string; value: number | null; color?: string; note?: string};

/** Vertical bars with value labels; negative values grow downward from the zero line. */
export default function BarChart({bars, format, label, height = 180}: {bars: Bar[]; format: (value: number) => string; label: string; height?: number}) {
  const values = bars.map(b => b.value ?? 0);
  const max = Math.max(...values, 0);
  const min = Math.min(...values, 0);
  const span = max - min || 1;
  const zero = (max / span) * 100;
  return (
    <div className="bar-chart" role="img" aria-label={label}>
      <div className="bar-area" style={{height}}>
        <div className="bar-zero" style={{top: `calc(18px + (100% - 18px) * ${zero / 100})`}} />
        {bars.map(bar => {
          const v = bar.value;
          const size = v === null ? 0 : (Math.abs(v) / span) * 100;
          return (
            <div className="bar-slot" key={bar.label} title={`${bar.label}: ${v === null ? 'sem dado' : format(v)}${bar.note ? ' · ' + bar.note : ''}`}>
              {v !== null ? (
                <div className={`bar-fill ${v < 0 ? 'negative' : ''}`} style={{height: `${Math.max(size, 1)}%`, top: v < 0 ? `${zero}%` : `${zero - size}%`, background: v < 0 ? undefined : bar.color}}>
                  <span className={v < 0 ? 'below' : ''}>{format(v)}</span>
                </div>
              ) : (
                <span className="bar-missing" style={{top: `${zero}%`}}>—</span>
              )}
            </div>
          );
        })}
      </div>
      <div className="bar-labels">
        {bars.map(bar => <span key={bar.label}>{bar.label}</span>)}
      </div>
    </div>
  );
}
