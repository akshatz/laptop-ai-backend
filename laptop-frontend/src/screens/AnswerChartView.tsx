import { useState } from 'react';
import type { AnswerChart } from '../api';
import Plot from './Plot';

// The charts are built in Python (laptop-backend/chart_figures.py); this only offers the types it
// sent and lists the figures, so they read without colour or hovering.
export default function AnswerChartView({ chart }: { chart: AnswerChart }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const view = chart.views.find(v => v.type === (chosen ?? chart.selected)) ?? chart.views[0];
  const amount = (v: number | null) => (v === null ? '–' : chart.prefix + v.toLocaleString('en-IN')
    + (chart.suffix ? (chart.suffix === '%' ? '' : ' ') + chart.suffix : ''));
  const columns: { name: string; value: (p: AnswerChart['points'][number]) => number | null }[] = chart.series?.length
    ? chart.series.map((name, i) => ({ name, value: p => p.values![i] }))
    : ([['low', 'Low'], ['high', 'High'], ['base', 'Value']] as const)
      .filter(([key]) => chart.points.some(p => p[key] !== null))
      .map(([key, name]) => ({ name, value: p => p[key] }));

  return (
    <figure className="price-chart">
      <figcaption>Figures from this answer. Check them against the sources.</figcaption>
      {chart.note && !chosen && <p className="chart-note">{chart.note}</p>}
      {chart.views.length > 1 && (
        <div className="chart-types" role="group" aria-label="Chart type">
          {chart.views.map(v => (
            <button type="button" key={v.type} aria-pressed={v === view} onClick={() => setChosen(v.type)}>{v.name}</button>
          ))}
        </div>
      )}
      <Plot figure={view.figure} />
      <table className="chart-table">
        <thead><tr><th>Name</th>{columns.map(c => <th key={c.name}>{c.name}</th>)}</tr></thead>
        <tbody>
          {chart.points.map((p, i) => (
            <tr key={i}><th>{p.label}</th>{columns.map(c => <td key={c.name}>{amount(c.value(p))}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
