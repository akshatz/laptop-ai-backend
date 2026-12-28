import { useEffect, useRef, useState, type DragEvent } from 'react';
import { api, documentUrl, type Chat, type ChatDocument, type UploadedDocument } from '../api';
import { fromUploaded, type UploadItem } from './UploadSnackbar';

interface Props {
  chat: Chat | null;
  ensureChat: () => Promise<Chat | null>;
  onError: (prefix: string, err: unknown) => void;
  onBack: () => void;
  setUploads: (update: (items: UploadItem[]) => UploadItem[]) => void;
  // Changes when a background embedding finishes.
  reloadKey: number;
}

export const MAX_FILES = 5;
export const MAX_BYTES = 10 * 1024 * 1024;

const size = (n: number) => (n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);

const STATUS_LABEL: Record<ChatDocument['status'], string> = {
  embedding: '⏳ Embedding', ready: '✓ Ready', failed: '✕ Failed', replaced: 'Replaced',
};

export default function DocumentsView({ chat, ensureChat, onError, onBack, setUploads, reloadKey }: Props) {
  const [picked, setPicked] = useState<File[]>([]);
  const [pasted, setPasted] = useState('');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const [dragging, setDragging] = useState(false);
  const [docs, setDocs] = useState<ChatDocument[] | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const [rating, setRating] = useState(false);

  // Downloads the CSV with a recommendation column; the file isn't stored.
  async function recommend(file: File) {
    setRating(true);
    try {
      const url = URL.createObjectURL(await api.recommendStocks(file));
      const link = document.createElement('a');
      link.href = url;
      link.download = file.name.replace(/\.csv$/i, '') + '-recommendations.csv';
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      onError('Could not add recommendations: ', err);
    } finally {
      setRating(false);
    }
  }

  const reload = () => api.documents().then(setDocs).catch(err => onError('Could not load your documents: ', err));
  useEffect(() => { reload(); }, [reloadKey]);

  function addFiles(list: FileList | null) {
    if (!list) return;
    const all = [...picked, ...Array.from(list)];
    const tooBig = all.find(f => f.size > MAX_BYTES);
    if (tooBig) { setNote(`${tooBig.name} is larger than 10 MB.`); return; }
    if (all.length > MAX_FILES) { setNote(`At most ${MAX_FILES} files at a time.`); return; }
    setNote('');
    setPicked(all);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    addFiles(e.dataTransfer.files);
  }

  // Uploading only stores the files; embedding them runs in the background and the snackbar
  // (UploadSnackbar) shows its progress, so the page is free again as soon as the upload is done.
  async function upload() {
    if (!picked.length && !pasted.trim()) { setNote('Choose a file first.'); return; }
    setBusy(true);
    setNote('');
    const target = await ensureChat();
    if (!target) { setBusy(false); return; }
    const files = picked, text = pasted.trim();
    const batch = Date.now() + ':';
    const names = [...files.map(f => f.name), ...(text ? ['Pasted text'] : [])];
    const placeholders = names.map((filename, i): UploadItem => ({ key: batch + i, filename, status: 'uploading' }));
    setUploads(items => [...items.filter(i => i.status !== 'ready' && i.status !== 'duplicate'), ...placeholders]);
    try {
      const results: UploadedDocument[] = [];
      if (files.length) results.push(...(await api.upload(target.id, files)).documents);
      if (text) results.push(...(await api.ingest(target.id, [text])).documents);
      setUploads(items => [...items.filter(i => !i.key.startsWith(batch)), ...results.map(fromUploaded)]);
      setPicked([]);
      setPasted('');
      setNote(`Uploaded to “${target.title}”. You can ask about them in the chat once they're ready.`);
      reload();
    } catch (err) {
      setUploads(items => items.filter(i => !i.key.startsWith(batch)));
      onError('Upload failed: ', err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="documents">
      <h2>Add documents</h2>
      <p className="muted">
        Files are read and added as context for {chat ? <strong>{chat.title}</strong> : 'a new chat'}.
        PDF (with selectable text), Word (.docx) or text files; up to {MAX_FILES} at a time, 10 MB each.
        Everyone signed in can see and open them under 🗂️ All documents.
      </p>

      <div className={'dropzone' + (dragging ? ' dragging' : '')}
        onDragOver={e => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)} onDrop={onDrop}
        onClick={() => inputRef.current?.click()} role="button" tabIndex={0}
        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click(); }}>
        <div className="dropzone-icon">⬆</div>
        <div><strong>Choose files</strong> or drag them here</div>
        <input ref={inputRef} type="file" multiple hidden
          onChange={e => { addFiles(e.target.files); e.target.value = ''; }} />
      </div>

      {picked.length > 0 && (
        <ul className="picked">
          {picked.map((f, i) => (
            <li key={i}>
              📄 {f.name} <span className="muted">{size(f.size)}</span>
              <button type="button" className="icon-button" aria-label={`Remove ${f.name}`}
                onClick={() => setPicked(p => p.filter((_, j) => j !== i))}>✕</button>
            </li>
          ))}
        </ul>
      )}

      <details className="paste">
        <summary>Or paste text instead</summary>
        <textarea value={pasted} onChange={e => setPasted(e.target.value)} placeholder="Paste text here" />
      </details>

      {note && <p className="note">{note}</p>}
      <div className="actions">
        <button type="button" className="primary" onClick={upload} disabled={busy}>{busy ? 'Uploading…' : 'Add to chat'}</button>
        {chat && <button type="button" onClick={onBack}>Back to chat</button>}
      </div>

      <h2 className="docs-heading">Stock recommendations</h2>
      <p className="muted">
        Choose a CSV with a <code>symbol</code> or <code>company</code> column (optional <code>exchange</code>,
        default NSE; up to 50 rows). You get it back with a BUY / HOLD / SELL <code>recommendation</code> column.
        Rule-based on past prices only, not investment advice. Large files can take a few minutes.
      </p>
      <input type="file" accept=".csv" disabled={rating} aria-label="CSV of stocks"
        onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) recommend(f); }} />
      {rating && <p className="note">Looking up the stocks…</p>}

      <h2 className="docs-heading">My documents</h2>
      {docs === null ? <p className="muted">Loading…</p> : docs.length === 0 ? (
        <p className="muted">You haven't added any documents yet.</p>
      ) : (
        <table className="doc-table">
          <thead><tr><th>Name</th><th>Status</th><th>Size</th><th>Added</th></tr></thead>
          <tbody>
            {docs.map(d => (
              <tr key={d.id}>
                <td>
                  <a href={documentUrl(d.id)} target="_blank" rel="noreferrer">📄 {d.filename}</a>
                  {d.version > 1 && <span className="muted"> v{d.version}</span>}
                </td>
                <td className={'doc-status ' + d.status} title={d.error ?? undefined}>{STATUS_LABEL[d.status] ?? d.status}</td>
                <td>{size(d.size_bytes)}</td>
                <td>{new Date(d.created_at).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
