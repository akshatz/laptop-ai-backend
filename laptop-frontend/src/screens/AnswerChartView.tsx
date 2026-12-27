import { useState } from 'react';
import type { AnswerChart } from '../api';
import MultiChart from './MultiChart';
import Plot, { type Trace } from './Plot';
import { askedType, CHART_NAMES, slices, unsuitable, type ChartType } from './chartTypes';

type Point = AnswerChart['points'][number];
type Amount = (v: number) => string;

function valueText(p: Point, amount: Amount) {
  const range = p.low !== null && p.high !== null;
  return [
    range ? `${amount(p.low!)} – ${amount(p.high!)}` : '',
    p.low !== null && !range ? `low ${amount(p.low)}` : '',
    p.high !== null && !range ? `high ${amount(p.high)}` : '',
    p.base !== null ? (range ? `base ${amount(p.base)}` : amount(p.base)) : '',
  ].filter(Boolean).join(', ');
}

const isRanged = (points: Point[]) => points.some(p => p.low !== null || p.high !== null);

// The traces for one chart type. Colours are CSS var() names, resolved by Plot.
function traces(chart: AnswerChart, type: ChartType, amount: Amount): Trace[] {
  const { points } = chart;
  const labels = points.map(p => p.label);
  const text = points.map(p => valueText(p, amount));
  if (type === 'pie') {
    const parts = slices(chart);
    return [{ type: 'pie', labels: parts.map(s => s.label), values: parts.map(s => s.value), sort: false,
      marker: { colors: parts.map((_, i) => sliceColour(parts, i)) }, textinfo: 'percent' }];
  }
  if (type === 'stack') {
    const parts = slices(chart);
    return parts.map((s, i) => ({ type: 'bar', orientation: 'h', name: s.label, x: [s.value], y: ['Total'],
      marker: { color: sliceColour(parts, i) }, hovertext: [`${s.label}: ${amount(s.value)}`], hoverinfo: 'text' }));
  }
  if (type === 'line') {
    const ranges = points.filter(p => p.low !== null && p.high !== null);
    const band = (key: 'low' | 'high'): Trace => ({ type: 'scatter', mode: 'lines', x: ranges.map(p => p.label),
      y: ranges.map(p => p[key]), line: { width: 0 }, fill: key === 'high' ? 'tonexty' : 'none', opacity: 0.3,
      marker: { color: 'var(--accent)' }, hoverinfo: 'skip' });
    return [band('low'), band('high'), { type: 'scatter', mode: 'lines+markers', x: labels, y: points.map(p => p.base),
      connectgaps: true, marker: { color: 'var(--accent)', size: 9 }, line: { color: 'var(--accent)' },
      hovertext: text, hoverinfo: 'x+text' }];
  }
  // Bars and columns: from zero; a range floats from low to high, with a dot at the base.
  const flat = type === 'bar';
  const range = points.map(p => p.low !== null && p.high !== null);
  const lengths = points.map((p, i) => (range[i] ? p.high! - p.low! : p.base ?? p.low ?? p.high));
  const starts = points.map((p, i) => (range[i] ? p.low! : 0));
  const dots = points.map((p, i) => (range[i] ? p.base : null));
  const along = (values: (number | null)[]) => (flat ? { x: values, y: labels, orientation: 'h' } : { x: labels, y: values });
  return [
    { type: 'bar', ...along(lengths), base: starts, marker: { color: 'var(--accent)' }, hovertext: text, hoverinfo: 'text' },
    { type: 'scatter', mode: 'markers', ...along(dots), marker: { color: 'var(--fg)', size: 9 }, hoverinfo: 'skip' },
  ];
}

const sliceColour = (parts: { other?: boolean }[], i: number) =>
  parts[i].other ? 'var(--muted)' : `var(--series-${i + 1})`;

// The figures as a table. For pie and stacked charts it is also the colour key, with each share.
function DataTable({ chart, type, amount }: { chart: AnswerChart; type: ChartType; amount: Amount }) {
  if (type === 'pie' || type === 'stack') {
    const parts = slices(chart);
    const total = parts.reduce((sum, s) => sum + s.value, 0);
    return (
      <table className="chart-table">
        <thead><tr><th>Name</th><th>Value</th><th>Share</th></tr></thead>
        <tbody>
          {parts.map((s, i) => (
            <tr key={s.label}>
              <th><i style={{ background: sliceColour(parts, i) }} aria-hidden="true" />{s.label}</th>
              <td>{amount(s.value)}</td>
              <td>{Math.round((s.value / total) * 100)}%</td>
            </tr>
          ))}
        </tbody>
        <tfoot><tr><th>Total</th><td>{amount(total)}</td><td>100%</td></tr></tfoot>
      </table>
    );
  }
  const columns = ([['low', 'Low'], ['high', 'High'], ['base', isRanged(chart.points) ? 'Base' : 'Value']] as const)
    .filter(([key]) => chart.points.some(p => p[key] !== null));
  return (
    <table className="chart-table">
      <thead><tr><th>Name</th>{columns.map(([key, name]) => <th key={key}>{name}</th>)}</tr></thead>
      <tbody>
        {chart.points.map(p => (
          <tr key={p.label}>
            <th>{p.label}</th>
            {columns.map(([key]) => <td key={key}>{p[key] === null ? '–' : amount(p[key]!)}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// The figures an answer lists, label by label. Every value is also written out, so the chart reads
// without colour or hovering. The type named in the question shows first, if it suits the data.
function SingleChart({ chart, question }: { chart: AnswerChart; question: string }) {
  const asked = askedType(question);
  const [chosen, setChosen] = useState<ChartType | null>(null);
  const wanted = chosen ?? asked ?? 'bar';
  const type = unsuitable(wanted, chart) ? 'bar' : wanted;
  const why = asked && !chosen ? unsuitable(asked, chart) : null;
  const amount: Amount = v => chart.prefix + v.toLocaleString('en-IN')
    + (chart.suffix ? (chart.suffix === '%' ? '' : ' ') + chart.suffix : '');
  const types = (Object.keys(CHART_NAMES) as ChartType[]).filter(t => !unsuitable(t, chart));
  const key = !isRanged(chart.points) ? ''
    : type === 'line' ? ' (shaded: low to high, line: base value)' : type === 'column' ? ' (column: low to high, dot: base value)' : ' (bar: low to high, dot: single or base value)';
  return (
    <figure className="price-chart">
      <figcaption>Figures from this answer{key}. Check them against the sources.</figcaption>
      {why && <p className="chart-note">Showing bars instead of a {asked} chart: {why}.</p>}
      {types.length > 1 && (
        <div className="chart-types" role="group" aria-label="Chart type">
          {types.map(t => (
            <button type="button" key={t} aria-pressed={t === type} onClick={() => setChosen(t)}>{CHART_NAMES[t]}</button>
          ))}
        </div>
      )}
      <Plot name={question} data={traces(chart, type, amount)} layout={{
        height: type === 'bar' ? Math.max(200, 36 * chart.points.length + 80) : type === 'stack' ? 200 : 300,
        barmode: type === 'stack' ? 'stack' : 'overlay',
        showlegend: type === 'pie' || type === 'stack',
        ...(type === 'bar' ? { yaxis: { autorange: 'reversed', type: 'category', automargin: true } }
          : type === 'stack' ? {} : { xaxis: { type: 'category', automargin: true } }),
      }} />
      <DataTable chart={chart} type={type} amount={amount} />
    </figure>
  );
}

export default function AnswerChartView(props: { chart: AnswerChart; question: string }) {
  return props.chart.series?.length ? <MultiChart {...props} /> : <SingleChart {...props} />;
}
