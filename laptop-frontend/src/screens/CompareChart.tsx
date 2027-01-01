import { useEffect, useState } from 'react';
import { api, type ChartRange, type PriceHistory } from '../api';
import Plot from './Plot';
import { RANGES, RangeButtons } from './PriceChart';

// Several stocks on one chart, each as its change in percent over the chosen time, so that
// different prices (and currencies) compare.
export default function CompareChart({ symbols }: { symbols: string[] }) {
  const [range, setRange] = useState<ChartRange>('1mo');
  const [loaded, setLoaded] = useState<{ key: string; data?: PriceHistory[]; error?: string } | null>(null);
  const key = `${symbols.join(' ')} ${range}`;

  useEffect(() => {
    let stale = false;
    Promise.all(symbols.map(s => api.priceHistory(s, range)))
      .then(data => { if (!stale) setLoaded({ key, data }); })
      .catch(err => { if (!stale) setLoaded({ key, error: err instanceof Error ? err.message : String(err) }); });
    return () => { stale = true; };
  }, [key]);

  const current = loaded?.key === key ? loaded : null;
  const lines = (current?.data ?? []).map((history, i) => {
    const from = history.previous_close ?? history.points[0]?.close;
    return {
      symbol: symbols[i],
      x: history.points.map(p => (range === '1d' ? p.at.slice(11) : p.at)),
      y: history.points.map(p => (from ? Math.round((p.close / from - 1) * 10000) / 100 : 0)),
    };
  });
  const figure = {
    data: lines.map(l => ({ type: 'scatter', mode: l.y.length > 1 ? 'lines' : 'markers', x: l.x, y: l.y, name: l.symbol })),
    layout: {
      title: { text: `Change in %, ${RANGES.find(r => r[0] === range)![1]}` },
      xaxis: { type: range === '1d' ? 'category' : 'date', nticks: 6 },
      yaxis: { ticksuffix: '%' },
      showlegend: true, legend: { orientation: 'h' },
      height: 320, margin: { l: 55, r: 15, t: 40, b: 40 },
    },
  };

  return (
    <figure className="price-chart">
      <RangeButtons range={range} onChange={setRange} />
      {!current ? <p className="chart-note">Loading…</p>
        : current.error ? <p className="chart-note">{current.error}</p>
        : (
          <>
            <figcaption>
              {lines.map(l => `${l.symbol} ${l.y.length ? `${l.y[l.y.length - 1]}%` : 'no data'}`).join(' · ')}. May be delayed.
            </figcaption>
            <Plot figure={figure} />
          </>
        )}
    </figure>
  );
}
