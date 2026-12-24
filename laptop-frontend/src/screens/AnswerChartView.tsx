import { useState } from 'react';
import type { AnswerChart } from '../api';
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

const allValues = (points: Point[]) =>
  points.flatMap(p => [p.low, p.high, p.base]).filter((v): v is number => v !== null);
const isRanged = (points: Point[]) => points.some(p => p.low !== null || p.high !== null);

function Bars({ points, amount }: { points: Point[]; amount: Amount }) {
  const values = allValues(points);
  const ranged = isRanged(points);
  // Plain values are bars from zero; ranges are placed on their own scale.
  const min = ranged ? Math.min(...values) : Math.min(0, ...values);
  const max = ranged ? Math.max(...values) : Math.max(0, ...values);
  const at = (v: number) => (max === min ? 50 : ((v - min) / (max - min)) * 100);
  return (
    <>
      {points.map(p => {
        const range = p.low !== null && p.high !== null;
        const dot = p.base ?? (range ? null : p.low ?? p.high);
        const bar = range ? [p.low!, p.high!] : !ranged && dot !== null ? [Math.min(0, dot), Math.max(0, dot)] : null;
        const label = valueText(p, amount);
        return (
          <div key={p.label} className="price-row" title={`${p.label}: ${label}`}>
            <span>{p.label}</span>
            <span className="price-track" aria-hidden="true">
              {bar && <span className="price-range" style={{ left: `${at(bar[0])}%`, width: `${at(bar[1]) - at(bar[0])}%` }} />}
              {ranged && dot !== null && <span className="price-base" style={{ left: `${at(dot)}%` }} />}
            </span>
            <span>{label}</span>
          </div>
        );
      })}
    </>
  );
}

// The line joins the base (or single) values; a shaded band shows low to high where given.
function Line({ points, amount }: { points: Point[]; amount: Amount }) {
  const W = 640, H = 240, LEFT = 70, RIGHT = 20, TOP = 12, BOTTOM = 28;
  const values = allValues(points);
  const lowest = Math.min(...values), highest = Math.max(...values);
  const pad = (highest - lowest) * 0.05 || Math.abs(highest) * 0.05 || 1;
  const min = lowest - pad, max = highest + pad;
  const x = (i: number) => LEFT + (i * (W - LEFT - RIGHT)) / (points.length - 1);
  const y = (v: number) => TOP + ((max - v) / (max - min)) * (H - TOP - BOTTOM);
  const indexed = points.map((p, i) => ({ p, i }));
  const bases = indexed.filter(({ p }) => p.base !== null);
  const ranges = indexed.filter(({ p }) => p.low !== null && p.high !== null);
  const band = [
    ...ranges.map(({ p, i }) => `${x(i)},${y(p.high!)}`),
    ...[...ranges].reverse().map(({ p, i }) => `${x(i)},${y(p.low!)}`),
  ].join(' ');
  // Every label would overlap past about 8.
  const every = Math.ceil(points.length / 8);
  return (
    <>
      <svg className="chart-line" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Line chart; the values are listed below">
        {[lowest, (lowest + highest) / 2, highest].map((v, k) => (
          <g key={k}>
            <line className="grid" x1={LEFT} x2={W - RIGHT} y1={y(v)} y2={y(v)} />
            <text x={LEFT - 8} y={y(v) + 4} textAnchor="end">{amount(Math.round(v))}</text>
          </g>
        ))}
        {ranges.length > 1 && <polygon className="band" points={band} />}
        {bases.length > 1 && <polyline className="line" points={bases.map(({ p, i }) => `${x(i)},${y(p.base!)}`).join(' ')} />}
        {indexed.map(({ p, i }) => (
          <g key={p.label}>
            {p.base !== null && <circle className="dot" cx={x(i)} cy={y(p.base)} r={5} />}
            {i % every === 0 && <text x={x(i)} y={H - 8} textAnchor="middle">{p.label.slice(0, 10)}</text>}
            {/* A wide invisible strip, so hovering anywhere above a label shows its values. */}
            <rect className="hit" x={x(i) - 20} y={TOP} width={40} height={H - TOP - BOTTOM}>
              <title>{`${p.label}: ${valueText(p, amount)}`}</title>
            </rect>
          </g>
        ))}
      </svg>
      <ul className="chart-values">
        {points.map(p => <li key={p.label}><span>{p.label}</span> {valueText(p, amount)}</li>)}
      </ul>
    </>
  );
}

function Pie({ chart, amount }: { chart: AnswerChart; amount: Amount }) {
  const parts = slices(chart);
  const total = parts.reduce((sum, s) => sum + s.value, 0);
  let done = 0;
  const corner = (share: number) => {
    const angle = 2 * Math.PI * share - Math.PI / 2;
    return `${100 + 96 * Math.cos(angle)},${100 + 96 * Math.sin(angle)}`;
  };
  const colour = (i: number) => (parts[i].other ? 'var(--muted)' : `var(--series-${i + 1})`);
  return (
    <div className="chart-pie">
      <svg viewBox="0 0 200 200" role="img" aria-label="Pie chart; the values are listed beside it">
        {parts.map((s, i) => {
          const from = done / total, to = (done += s.value) / total;
          return (
            <path key={s.label} fill={colour(i)}
              d={`M100,100 L${corner(from)} A96,96 0 ${to - from > 0.5 ? 1 : 0} 1 ${corner(to)} Z`}>
              <title>{`${s.label}: ${amount(s.value)}`}</title>
            </path>
          );
        })}
      </svg>
      <ul className="chart-values">
        {parts.map((s, i) => (
          <li key={s.label}>
            <i style={{ background: colour(i) }} aria-hidden="true" />
            <span>{s.label}</span> {amount(s.value)} ({Math.round((s.value / total) * 100)}%)
          </li>
        ))}
      </ul>
    </div>
  );
}

// The figures an answer lists, label by label. Every value is also written out, so the chart reads
// without colour or hovering. The type named in the question shows first, if it suits the data.
export default function AnswerChartView({ chart, question }: { chart: AnswerChart; question: string }) {
  const asked = askedType(question);
  const [chosen, setChosen] = useState<ChartType | null>(null);
  const wanted = chosen ?? asked ?? 'bar';
  const type = unsuitable(wanted, chart) ? 'bar' : wanted;
  const why = asked && !chosen ? unsuitable(asked, chart) : null;
  const amount: Amount = v => chart.prefix + v.toLocaleString('en-IN')
    + (chart.suffix ? (chart.suffix === '%' ? '' : ' ') + chart.suffix : '');
  const types = (Object.keys(CHART_NAMES) as ChartType[]).filter(t => !unsuitable(t, chart));
  const key = !isRanged(chart.points) ? ''
    : type === 'line' ? ' (shaded: low to high, line: base value)' : ' (bar: low to high, dot: single or base value)';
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
      {type === 'bar' && <Bars points={chart.points} amount={amount} />}
      {type === 'line' && <Line points={chart.points} amount={amount} />}
      {type === 'pie' && <Pie chart={chart} amount={amount} />}
    </figure>
  );
}
