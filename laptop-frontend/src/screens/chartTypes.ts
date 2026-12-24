import type { AnswerChart } from '../api';

export type ChartType = 'bar' | 'line' | 'pie';
export const CHART_NAMES: Record<ChartType, string> = { bar: 'Bars', line: 'Line', pie: 'Pie' };

type Point = AnswerChart['points'][number];

// Labels that have an order of their own: years, months, weekdays, "Day 2", "Q3".
const ORDERED = /^((FY\s?)?(19|20)\d\d\b|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|(mon|tue|wed|thu|fri|sat|sun)[a-z]*day\b|(day|week|month|year|quarter|q)\s?\d)/i;

const ordered = (points: Point[]) => points.every(p => ORDERED.test(p.label));

/** Why this data can't be drawn that way, or null when it can. */
export function unsuitable(type: ChartType, chart: AnswerChart): string | null {
  const points = chart.points;
  if (type === 'line') {
    if (!ordered(points)) return 'a line needs labels in an order, such as years or months';
    const bases = points.filter(p => p.base !== null).length;
    const ranges = points.filter(p => p.low !== null && p.high !== null).length;
    if (bases < 2 && ranges < 2) return 'there are too few values to join';
  }
  if (type === 'pie') {
    if (ordered(points)) return 'these are values over time, not parts of a whole';
    if (points.some(p => p.low !== null || p.high !== null || p.base === null || p.base <= 0)) {
      return 'a pie needs one positive value for each label';
    }
    const total = points.reduce((sum, p) => sum + p.base!, 0);
    if (chart.suffix === '%' && (total < 99 || total > 101)) return 'these percentages don’t add up to 100';
  }
  return null;
}

/** The type named in the question ("pie chart", "line graph", "trend"), if any. */
export function askedType(question: string): ChartType | null {
  if (/\bpie[\s-]*(chart|graph)\b/i.test(question)) return 'pie';
  if (/\bline[\s-]+(graph|chart|plot)\b|\btrend\b/i.test(question)) return 'line';
  if (/\bbar[\s-]+(graph|chart|plot)\b|\bbars\b/i.test(question)) return 'bar';
  return null;
}

/** Pie slices: the labels as they are, or the 7 largest and the rest as "Other" past 8 (there are
 *  8 colours). */
export function slices(chart: AnswerChart): { label: string; value: number; other?: boolean }[] {
  const all = chart.points.map(p => ({ label: p.label, value: p.base! }));
  if (all.length <= 8) return all;
  const kept = new Set([...all].sort((a, b) => b.value - a.value).slice(0, 7));
  const rest = all.filter(s => !kept.has(s)).reduce((sum, s) => sum + s.value, 0);
  return [...all.filter(s => kept.has(s)), { label: 'Other', value: rest, other: true }];
}
