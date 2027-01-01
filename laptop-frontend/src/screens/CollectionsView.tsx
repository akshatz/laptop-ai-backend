import { useEffect, useState, type FormEvent } from 'react';
import { api, type ChatDocument, type Collection } from '../api';

// Named sets of documents, picked per chat with 📚 in the message box.
export default function CollectionsView({ onError }: { onError: (prefix: string, err: unknown) => void }) {
  const [collections, setCollections] = useState<Collection[] | null>(null);
  const [documents, setDocuments] = useState<ChatDocument[]>([]);
  const [name, setName] = useState('');

  useEffect(() => {
    Promise.all([api.collections(), api.documents(true)])
      // Only copies answers can use have anything to search.
      .then(([c, d]) => { setCollections(c); setDocuments(d.filter(x => x.status === 'ready')); })
      .catch(err => onError('Could not load the collections: ', err));
  }, []);

  const replace = (next: Collection) => setCollections(cs => cs!.map(c => (c.id === next.id ? next : c)));

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      const created = await api.createCollection(name.trim());
      setCollections(cs => [...(cs ?? []), created]);
      setName('');
    } catch (err) { onError('Could not create the collection: ', err); }
  }

  async function setIds(c: Collection, ids: string[]) {
    try { replace(await api.setCollectionDocuments(c.id, ids)); }
    catch (err) { onError('Could not change the collection: ', err); }
  }

  async function remove(c: Collection) {
    if (!confirm(`Delete the collection “${c.name}”? Its documents are kept.`)) return;
    try {
      await api.deleteCollection(c.id);
      setCollections(cs => cs!.filter(x => x.id !== c.id));
    } catch (err) { onError('Could not delete the collection: ', err); }
  }

  return (
    <section className="messages">
      <div className="thread">
        <p className="muted">Group documents, then pick a collection in any chat with 📚 in the message box. Everyone can use it.</p>
        <form onSubmit={create} className="new-collection">
          <input value={name} onChange={e => setName(e.target.value)} maxLength={100}
            placeholder="New collection name" aria-label="New collection name" />
          <button type="submit" disabled={!name.trim()}>Create</button>
        </form>
        {collections?.length === 0 && <p className="muted">No collections yet.</p>}
        {collections?.map(c => {
          const ids = c.documents.map(d => d.id);
          const others = documents.filter(d => !ids.includes(d.id));
          return (
            <div key={c.id} className="card">
              <strong>{c.name}</strong> <small className="muted">by {c.owner_name}</small>
              <ul>
                {c.documents.map(d => (
                  <li key={d.id}>
                    {d.filename}{' '}
                    {c.can_edit && (
                      <button type="button" aria-label={`Remove ${d.filename}`} title="Remove from the collection"
                        onClick={() => setIds(c, ids.filter(x => x !== d.id))}>✕</button>
                    )}
                  </li>
                ))}
              </ul>
              {c.can_edit && (
                <>
                  <select value="" aria-label={`Add a document to ${c.name}`}
                    onChange={e => setIds(c, [...ids, e.target.value])}>
                    <option value="" disabled>Add a document…</option>
                    {others.map(d => <option key={d.id} value={d.id}>{d.filename} ({d.owner_name})</option>)}
                  </select>
                  <button type="button" onClick={() => remove(c)}>Delete collection</button>
                </>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
