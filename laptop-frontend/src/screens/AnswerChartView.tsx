import type { AnswerChart } from '../api';

// The figures an answer lists, label by label. Every value is also written beside its bar, so the
// chart reads without colour or hovering.
export default function AnswerChartView({ chart }: { chart: AnswerChart }) {
  const amount = (v: number) => chart.prefix + v.toLocaleString('en-IN')
    + (chart.suffix ? (chart.suffix === '%' ? '' : ' ') + chart.suffix : '');
  const values = chart.points.flatMap(p => [p.low, p.high, p.base]).filter((v): v is number => v !== null);
  const ranged = chart.points.some(p => p.low !== null || p.high !== null);
  // Plain values are bars from zero; ranges are placed on their own scale.
  const min = ranged ? Math.min(...values) : Math.min(0, ...values);
  const max = ranged ? Math.max(...values) : Math.max(0, ...values);
  const at = (v: number) => (max === min ? 50 : ((v - min) / (max - min)) * 100);
  return (
    <figure className="price-chart">
      <figcaption>
        Figures from this answer{ranged ? ' (bar: low to high, dot: single or base value)' : ''}. Check them against the sources.
      </figcaption>
      {chart.points.map(p => {
        const range = p.low !== null && p.high !== null;
        const label = [
          range ? `${amount(p.low!)} – ${amount(p.high!)}` : '',
          p.low !== null && !range ? `low ${amount(p.low)}` : '',
          p.high !== null && !range ? `high ${amount(p.high)}` : '',
          p.base !== null ? (range ? `base ${amount(p.base)}` : amount(p.base)) : '',
        ].filter(Boolean).join(', ');
        const dot = p.base ?? (range ? null : p.low ?? p.high);
        const bar = range ? [p.low!, p.high!] : !ranged && dot !== null ? [Math.min(0, dot), Math.max(0, dot)] : null;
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
    </figure>
  );
}
