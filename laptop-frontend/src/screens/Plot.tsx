import { useEffect, useRef, useState } from 'react';

// Draws a figure made by Python's plotly (laptop-backend/chart_figures.py). The library is large,
// so it is only loaded when the first chart is shown; its camera button saves a PNG.
export interface Figure {
  data: object[];
  layout: { title?: { text?: string } };
}

export default function Plot({ figure }: { figure: Figure }) {
  const box = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  // Redrawn only when the figure changes, not on every render while an answer streams.
  const key = JSON.stringify(figure);

  useEffect(() => {
    const el = box.current!;
    let gone = false;
    let plotly: typeof import('plotly.js-basic-dist-min').default | undefined;
    import('plotly.js-basic-dist-min').then(({ default: library }) => {
      if (gone) return;
      plotly = library;
      const background = getComputedStyle(document.body).backgroundColor;
      const title = figure.layout.title?.text ?? '';
      return library.react(el, figure.data, {
        ...figure.layout,
        font: { color: getComputedStyle(el).color },
        // Solid, so a saved picture is readable on any background.
        paper_bgcolor: background === 'rgba(0, 0, 0, 0)' ? '#fff' : background,
        plot_bgcolor: 'rgba(0,0,0,0)',
      }, {
        responsive: true,
        displaylogo: false,
        displayModeBar: true,
        modeBarButtonsToRemove: ['lasso2d', 'select2d'],
        toImageButtonOptions: {
          format: 'png', scale: 2,
          filename: title.replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '').slice(0, 60) || 'chart',
        },
      });
    }).catch(() => setFailed(true));
    return () => { gone = true; plotly?.purge(el); };
  }, [key]);

  return failed
    ? <p className="chart-note">The chart could not be loaded; the figures are listed below.</p>
    : <div ref={box} className="chart-plot" />;
}
