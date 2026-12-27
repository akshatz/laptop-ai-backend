import { useEffect, useRef, useState } from 'react';

// A Plotly chart. The library is large, so it is only loaded when the first chart is shown; its
// toolbar's camera button saves the chart as a PNG.
export type Trace = Record<string, unknown>;

// Plotly can't read CSS var(), so colours are looked up where the chart sits.
function resolve(value: unknown, styles: CSSStyleDeclaration): unknown {
  if (typeof value === 'string') {
    const name = /^var\((--[\w-]+)\)$/.exec(value)?.[1];
    return name ? styles.getPropertyValue(name).trim() : value;
  }
  if (Array.isArray(value)) return value.map(v => resolve(v, styles));
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, resolve(v, styles)]));
  }
  return value;
}

export default function Plot({ data, layout, name }: { data: Trace[]; layout: Record<string, unknown>; name: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  // Redrawn only when what it shows changes, not on every render while an answer streams.
  const key = JSON.stringify([data, layout, name]);

  useEffect(() => {
    const el = box.current!;
    let gone = false;
    let plotly: typeof import('plotly.js-basic-dist-min').default | undefined;
    import('plotly.js-basic-dist-min').then(({ default: library }) => {
      if (gone) return;
      plotly = library;
      const styles = getComputedStyle(el);
      const background = getComputedStyle(document.body).backgroundColor;
      return library.react(el, resolve(data, styles) as Trace[], {
        margin: { l: 60, r: 10, t: 30, b: 40 },
        font: { color: styles.color },
        // Solid, so a saved picture is readable on any background.
        paper_bgcolor: background === 'rgba(0, 0, 0, 0)' ? '#fff' : background,
        plot_bgcolor: 'rgba(0,0,0,0)',
        legend: { orientation: 'h' },
        ...layout,
      }, {
        responsive: true,
        displaylogo: false,
        displayModeBar: true,
        modeBarButtonsToRemove: ['lasso2d', 'select2d'],
        toImageButtonOptions: {
          format: 'png', scale: 2,
          filename: name.replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '').slice(0, 60) || 'chart',
        },
      });
    }).catch(() => setFailed(true));
    return () => { gone = true; plotly?.purge(el); };
  }, [key]);

  return failed
    ? <p className="chart-note">The chart could not be loaded; the figures are listed below.</p>
    : <div ref={box} className="chart-plot" />;
}
