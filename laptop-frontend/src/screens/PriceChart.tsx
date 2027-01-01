import { useEffect, useState } from 'react';
import { api, type ChartRange, type PriceHistory, type WebSource } from '../api';
import Plot from './Plot';

export const RANGES: [ChartRange, string][] = [['1d', '1D'], ['5d', '5D'], ['1mo', '1M'], ['3mo', '3M'],
  ['6mo', '6M'], ['ytd', 'YTD'], ['1y', '1Y'], ['5y', '5Y']];

// The stocks (BEL.NS) an answer's market data sources link to; no indices or exchange rates.
export function quoteSymbols(sources: WebSource[]): string[] {
  // Only the market data's own sources: a web result can link the same site for another listing
  // (INFY in New York, priced in dollars).
  const found = sources.filter(s => s.title.startsWith('Market data: ')).map(s => /^https:\/\/finance\.yahoo\.com\/quote\/([^/?#]+)/.exec(s.url)?.[1] ?? '');
  return [...new Set(found.filter(s => s && !s.startsWith('^') && !s.startsWith('%5E') && !s.endsWith('=X')))];
}

// The exchanges market-data serves: how a quote symbol ends, the name on the list, and how a question says it.
const EXCHANGES: { key: string; suffix: string; label: string; where: string }[] = [
  { key: 'NSE', suffix: '.NS', label: 'NSE (India)', where: 'on NSE' },
  { key: 'BSE', suffix: '.BO', label: 'BSE (India)', where: 'on BSE' },
  { key: 'US', suffix: '', label: 'NYSE / Nasdaq (US)', where: 'on the US market' },
  { key: 'LSE', suffix: '.L', label: 'London (LSE)', where: 'on LSE' },
  { key: 'XETRA', suffix: '.DE', label: 'Germany (Xetra, Frankfurt)', where: 'on Xetra' },
  { key: 'PARIS', suffix: '.PA', label: 'Paris', where: 'in Paris' },
  { key: 'TORONTO', suffix: '.TO', label: 'Toronto', where: 'in Toronto' },
  { key: 'AUSTRALIA', suffix: '.AX', label: 'Australia (ASX)', where: 'in Australia' },
  { key: 'TOKYO', suffix: '.T', label: 'Tokyo', where: 'in Tokyo' },
  { key: 'HONGKONG', suffix: '.HK', label: 'Hong Kong', where: 'in Hong Kong' },
  { key: 'SHANGHAI', suffix: '.SS', label: 'Shanghai', where: 'in Shanghai' },
  { key: 'SHENZHEN', suffix: '.SZ', label: 'Shenzhen', where: 'in Shenzhen' },
  { key: 'SINGAPORE', suffix: '.SI', label: 'Singapore', where: 'in Singapore' },
];

// An exchange the question already ends with ("… on Xetra"), which a new pick replaces instead of stacking.
const ENDS_WITH_EXCHANGE = new RegExp(
  `\\s+(?:${EXCHANGES.map(x => x.where.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})$`, 'i');

// The exchange a quote symbol (TCS.BO, 7203.T, AAPL) is listed on.
function exchangeOf(symbol: string): string {
  const dot = symbol.lastIndexOf('.');
  const suffix = dot > 0 ? symbol.slice(dot).toUpperCase() : '';
  return EXCHANGES.find(e => e.suffix && e.suffix === suffix)?.key ?? 'US';
}

// Picking another exchange asks the same question again with the exchange added, so the answer is
// the same kind (a price, a recommendation, a day's high), its text, signals and charts now from
// that exchange (a stock is often listed on several, or under another symbol).
export function ExchangeSelect({ sources, question, disabled, onPick }: {
  sources: WebSource[]; question: string; disabled: boolean; onPick: (question: string) => void;
}) {
  const symbols = quoteSymbols(sources);
  // No symbol when the company isn't listed on the exchange asked for: its source says where we looked.
  const asked = sources.map(s => /[?&]exchange=([A-Z]+)/.exec(s.url)?.[1]).find(Boolean);
  const current = symbols.length ? exchangeOf(symbols[0]) : asked;
  if (!current || !question) return null;
  return (
    <label className="exchange-select">
      Exchange{' '}
      <select value={current} disabled={disabled} onChange={e => {
        const where = EXCHANGES.find(x => x.key === e.target.value)!.where;
        onPick(`${question.replace(/[?.!\s]+$/, '').replace(ENDS_WITH_EXCHANGE, '')} ${where}?`);
      }}>
        {EXCHANGES.map(x => <option key={x.key} value={x.key}>{x.label}</option>)}
      </select>
    </label>
  );
}

export function RangeButtons({ range, onChange }: { range: ChartRange; onChange: (range: ChartRange) => void }) {
  return (
    <div className="chart-types" role="group" aria-label="Time range">
      {RANGES.map(([key, name]) => (
        <button type="button" key={key} aria-pressed={key === range} onClick={() => onChange(key)}>{name}</button>
      ))}
    </div>
  );
}

// A stock's price over a chosen time, one day unless another is picked.
export default function PriceChart({ symbol }: { symbol: string }) {
  const [range, setRange] = useState<ChartRange>('1d');
  const [loaded, setLoaded] = useState<{ range: ChartRange; data?: PriceHistory; error?: string } | null>(null);

  useEffect(() => {
    let stale = false;
    api.priceHistory(symbol, range)
      .then(data => { if (!stale) setLoaded({ range, data }); })
      .catch(err => { if (!stale) setLoaded({ range, error: err instanceof Error ? err.message : String(err) }); });
    return () => { stale = true; };
  }, [symbol, range]);

  const current = loaded?.range === range ? loaded : null;
  const points = current?.data?.points ?? [];
  const from = current?.data?.previous_close ?? points[0]?.close;
  const last = points[points.length - 1];
  const change = last && from ? last.close - from : 0;
  // Year to date starts its line at last year's close, which isn't one of this year's highs or lows.
  const within = range === 'ytd' && points.length > 1 && current?.data?.previous_close != null ? points.slice(1) : points;
  const highs = within.map(p => p.high ?? p.close);
  const lows = within.map(p => p.low ?? p.close);
  // Shaded under the line. The fill runs to zero, so the axis is set to the prices' own span.
  const prices = points.map(p => p.close);
  const bottom = Math.min(...prices);
  const top = Math.max(...prices);
  const pad = (top - bottom) * 0.1 || top * 0.005;
  const figure = {
    data: [{
      type: 'scatter', mode: points.length > 1 ? 'lines' : 'markers',
      x: points.map(p => (range === '1d' ? p.at.slice(11) : p.at)), y: points.map(p => p.close),
      line: { color: change < 0 ? '#d93025' : '#188038' }, name: symbol,
      fill: 'tozeroy', fillcolor: change < 0 ? 'rgba(217, 48, 37, 0.12)' : 'rgba(24, 128, 56, 0.12)',
    }],
    layout: {
      title: { text: `${symbol} ${RANGES.find(r => r[0] === range)![1]}` },
      xaxis: { type: range === '1d' ? 'category' : 'date', nticks: 6 },
      yaxis: { range: [bottom - pad, top + pad] },
      height: 280, margin: { l: 55, r: 15, t: 40, b: 40 },
    },
  };

  return (
    <figure className="price-chart">
      <RangeButtons range={range} onChange={setRange} />
      {!current ? <p className="chart-note">Loading…</p>
        : current.error ? <p className="chart-note">{current.error}</p>
        : !last ? <p className="chart-note">No prices in this range yet.</p>
        : (
          <>
            <figcaption>
              {last.close} ({change < 0 ? '▼' : '▲'} {Math.abs(change).toFixed(2)}, {from ? Math.abs(change / from * 100).toFixed(2) : '0.00'}%)
              {' · '}High {Math.max(...highs)} · Low {Math.min(...lows)} · as of {last.at}. May be delayed.
            </figcaption>
            <Plot figure={figure} />
          </>
        )}
    </figure>
  );
}
