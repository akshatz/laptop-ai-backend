import { useState } from 'react';
import type { AnswerChart } from '../api';
import Plot, { type Trace } from './Plot';

// Several figures per label (a table in the answer), all in one unit: side by side, stacked, or
// the first as columns with the others as lines. One scale from zero.
type Type = 'group' | 'stack' | 'combo';
const NAMES: Record<Type, string> = { group: 'Columns', stack: 'Stacked', combo: 'Bar + line' };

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
  const colour = (i: number) => `var(--series-${i + 1})`;
  const labels = chart.points.map(p => p.label);
  const data: Trace[] = series.map((name, s) => {
    const y = values.map(v => v[s]);
    const hover = { hovertext: y.map((v, i) => `${labels[i]}, ${name}: ${amount(v)}`), hoverinfo: 'text' };
    return type === 'combo' && s > 0
      ? { type: 'scatter', mode: 'lines+markers', name, x: labels, y, marker: { color: colour(s), size: 9 }, line: { color: colour(s) }, ...hover }
      : { type: 'bar', name, x: labels, y, marker: { color: colour(s) }, ...hover };
  });

  return (
    <figure className="price-chart">
      <figcaption>Figures from this answer. Check them against the sources.</figcaption>
      <div className="chart-types" role="group" aria-label="Chart type">
        {(Object.keys(NAMES) as Type[]).map(t => (
          <button type="button" key={t} aria-pressed={t === type} onClick={() => setChosen(t)}>{NAMES[t]}</button>
        ))}
      </div>
      <div className="chart-multi">
        <Plot name={question} data={data} layout={{
          height: 300, barmode: type === 'stack' ? 'stack' : 'group', showlegend: true,
          xaxis: { type: 'category', automargin: true },
        }} />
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
