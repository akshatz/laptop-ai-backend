import { useState } from 'react';
import type { AnswerChart } from '../api';

// Several figures per label (a table in the answer), all in one unit: side by side, stacked, or
// the first as columns with the others as lines. One scale from zero.
type Type = 'group' | 'stack' | 'combo';
const NAMES: Record<Type, string> = { group: 'Columns', stack: 'Stacked', combo: 'Bar + line' };
const W = 640, H = 260, LEFT = 70, TOP = 10, BOTTOM = 26;

function asked(question: string): Type {
  if (/\bstacked\b/i.test(question)) return 'stack';
  if (/\b(bar\s*(\+|and|&)\s*line|combo|combined|line)\b/i.test(question)) return 'combo';
  return 'group';
}

export default function MultiChart({ chart, question }: { chart: AnswerChart; question: string }) {
  const [chosen, setChosen] = useState<Type | null>(null);
  const type = chosen ?? asked(question);
  const series = chart.series!;
  const values = chart.points.map(p => p.values!);
  const amount = (v: number) => chart.prefix + v.toLocaleString('en-IN')
    + (chart.suffix ? (chart.suffix === '%' ? '' : ' ') + chart.suffix : '');
  const max = Math.max(...values.map(v => (type === 'stack' ? v.reduce((a, b) => a + b, 0) : Math.max(...v)))) || 1;
  const slot = (W - LEFT) / values.length;
  const y = (v: number) => TOP + (1 - v / max) * (H - TOP - BOTTOM);
  const colour = (i: number) => `var(--series-${i + 1})`;
  const columns = type === 'group' ? series.length : 1;
  const width = Math.min(36, (slot * 0.8) / columns);

  return (
    <figure className="price-chart">
      <figcaption>Figures from this answer. Check them against the sources.</figcaption>
      <div className="chart-types" role="group" aria-label="Chart type">
        {(Object.keys(NAMES) as Type[]).map(t => (
          <button type="button" key={t} aria-pressed={t === type} onClick={() => setChosen(t)}>{NAMES[t]}</button>
        ))}
      </div>
      <div className="chart-multi">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${NAMES[type]} chart; the values are in the table below`}>
          {[0, max / 2, max].map((v, k) => (
            <g key={k}>
              <line className="grid" x1={LEFT} x2={W} y1={y(v)} y2={y(v)} />
              <text x={LEFT - 8} y={y(v) + 4} textAnchor="end">{amount(Math.round(v * 10) / 10)}</text>
            </g>
          ))}
          {chart.points.map((p, i) => {
            const middle = LEFT + slot * (i + 0.5);
            let below = 0;
            return (
              <g key={i}>
                {values[i].map((v, s) => {
                  if (type === 'combo' && s > 0) return null;
                  const from = type === 'stack' ? below : 0;
                  below += v;
                  const x = middle - (width * columns) / 2 + (type === 'group' ? s * width : 0);
                  return (
                    <rect key={s} x={x + 1} width={width - 2} y={y(from + v)} height={y(from) - y(from + v)} fill={colour(s)}>
                      <title>{`${p.label}, ${series[s]}: ${amount(v)}`}</title>
                    </rect>
                  );
                })}
                <text x={middle} y={H - 6} textAnchor="middle">{p.label.slice(0, 12)}</text>
              </g>
            );
          })}
          {type === 'combo' && series.slice(1).map((name, k) => (
            <g key={name} fill={colour(k + 1)}>
              <polyline fill="none" stroke={colour(k + 1)} strokeWidth={2}
                points={values.map((v, i) => `${LEFT + slot * (i + 0.5)},${y(v[k + 1])}`).join(' ')} />
              {values.map((v, i) => (
                <circle key={i} cx={LEFT + slot * (i + 0.5)} cy={y(v[k + 1])} r={5}>
                  <title>{`${chart.points[i].label}, ${name}: ${amount(v[k + 1])}`}</title>
                </circle>
              ))}
            </g>
          ))}
        </svg>
        <table>
          <thead>
            <tr>
              <th />
              {series.map((name, s) => <th key={name}><i style={{ background: colour(s) }} aria-hidden="true" />{name}</th>)}
            </tr>
          </thead>
          <tbody>
            {chart.points.map((p, i) => (
              <tr key={i}>
                <th>{p.label}</th>
                {values[i].map((v, s) => <td key={s}>{amount(v)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}
