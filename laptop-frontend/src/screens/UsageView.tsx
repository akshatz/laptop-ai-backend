import { useEffect, useState } from 'react';
import { api, type UsageReport } from '../api';

interface Props {
  onError: (prefix: string, err: unknown) => void;
  /** The admins' page: everyone's totals. */
  everyone?: boolean;
}

const RANGES = [7, 30, 90, 365];
const pct = (n: number, of: number) => (of ? `${Math.round((n / of) * 100)}%` : '–');

export default function UsageView({ onError, everyone = false }: Props) {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<UsageReport | null>(null);

  useEffect(() => {
    let current = true; // a slower reply for an earlier range or page is ignored
    setData(null);
    (everyone ? api.kpi : api.usage)(days)
      .then(report => { if (current) setData(report); })
      .catch(err => onError('Could not load usage: ', err));
    return () => { current = false; };
  }, [days, everyone]);

  if (!data) return <section className="documents"><p className="muted">Loading…</p></section>;

  const tiles: [string, number, string?][] = [
    ['Questions', data.questions],
    everyone ? ['Active users', data.active_users] : ['Chats', data.chats],
    ['Web searches', data.web_searches, `${pct(data.web_searches, data.answers)} of answers`],
    ['Documents added', data.documents],
    ['Not answered', data.unanswered, `${pct(data.unanswered, data.answers)} of answers`],
    ['Regenerated', data.regenerated, `${pct(data.regenerated, data.answers)} of answers`],
    ...(everyone ? [['At limit', data.at_limit, `${pct(data.at_limit, data.answers)} of answers`] as [string, number, string]] : []),
    ['👍 / 👎', data.likes, `${data.dislikes} 👎`],
  ];

  return (
    <section className="documents">
      <div className="dash-head">
        <h2>{everyone ? 'KPI (everyone)' : 'My usage'}</h2>
        <select value={days} onChange={e => setDays(Number(e.target.value))} aria-label="Time range">
          {RANGES.map(d => <option key={d} value={d}>Last {d} days</option>)}
        </select>
      </div>

      <div className="tiles">
        {tiles.map(([label, value, note]) => (
          <div className="tile" key={label}><span>{label}</span><strong>{value}</strong>{note && <small>{note}</small>}</div>
        ))}
      </div>

      <h2 className="docs-heading">By day</h2>
      {data.by_day.length === 0 ? <p className="muted">Nothing asked in this period.</p> : (
        <table className="doc-table">
          <thead><tr><th>Date</th><th>Questions</th>{everyone && <th>Users</th>}</tr></thead>
          <tbody>
            {data.by_day.map(d => (
              <tr key={d.date}><td>{d.date}</td><td>{d.questions}</td>{everyone && <td>{d.users}</td>}</tr>
            ))}
          </tbody>
        </table>
      )}

      {data.by_model.length > 0 && (
        <>
          <h2 className="docs-heading">By model</h2>
          <table className="doc-table">
            <thead><tr><th>Model</th><th>Answers</th></tr></thead>
            <tbody>
              {data.by_model.map(m => (
                <tr key={m.model_id}><td>{m.model_id.replace(/:latest$/, '')}</td><td>{m.answers}</td></tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}
