import { Fragment, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { copyText } from '../copy';
import { chime, prepareSound } from '../sound';
import AnswerChartView from './AnswerChartView';
import DocumentsView, { MAX_BYTES, MAX_FILES } from './DocumentsView';
import FeedbackView from './FeedbackView';
import LibraryView from './LibraryView';
import VersionsView from './VersionsView';
import TrashView from './TrashView';
import CollectionsView from './CollectionsView';
import UsageView from './UsageView';
import AdminSessionsView from './AdminSessionsView';
import UploadSnackbar, { fromUploaded, type UploadItem } from './UploadSnackbar';
import { api, documentUrl, HttpError, SIGN_IN_URL, type Chat, type ChatDocument, type Collection, type Feedback, type Message, type SearchResult, type User } from '../api';

const isImage = (name: string) => /\.(png|jpe?g|gif|webp)$/i.test(name);

function fileIcon(name: string) {
  const n = name.toLowerCase();
  if (n.endsWith('.pdf')) return '📕';
  if (n.endsWith('.docx')) return '📘';
  if (/\.(png|jpe?g|gif|webp)$/.test(n)) return '🖼️';
  if (/\.(csv|tsv)$/.test(n)) return '📊';
  return '📄';
}

interface Props {
  // null: signed out; the same layout asks the person to sign in.
  user: User | null;
  notice: string;
  onSignOut: () => void;
  onSessionExpired: () => void;
}

const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0].toUpperCase()).join('') || '?';

type View = 'chat' | 'documents' | 'library' | 'versions' | 'feedback' | 'usage' | 'kpi' | 'sessions' | 'trash' | 'collections';
// laptop-backend's text for an answer stopped before it began (STOPPED_REPLY).
const STOPPED = '(Stopped before an answer.)';
type Shown = Pick<Message, 'role' | 'content' | 'web_searched' | 'web_sources' | 'follow_ups' | 'chart'> & Partial<Pick<Message, 'id' | 'feedback' | 'regenerations' | 'created_at' | 'earlier_versions'>>;

// The open screen and chat live in the URL hash (#/chat/<id>, #/documents, #/library, #/versions,
// #/feedback, #/usage, #/kpi, #/sessions; empty = Home), so a reload, Back/Forward or a copied link keeps them.
const VIEWS: View[] = ['documents', 'library', 'versions', 'feedback', 'usage', 'kpi', 'sessions', 'trash', 'collections'];
function readRoute(): { view: View; chatId: string | null } {
  const [, first, second] = location.hash.replace(/^#/, '').split('/');
  if (first === 'chat' && second) return { view: 'chat', chatId: decodeURIComponent(second) };
  if ((VIEWS as string[]).includes(first)) return { view: first as View, chatId: null };
  return { view: 'chat', chatId: null };
}
const routeHash = (view: View, chatId: string | null) =>
  view === 'chat' ? (chatId ? `#/chat/${encodeURIComponent(chatId)}` : '') : `#/${view}`;

// Messages this far apart get a time stamp between them.
const GAP_MS = 30 * 60_000;
// "Oct 14 16:57"
const stamp = (iso: string) => {
  const d = new Date(iso);
  return `${d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })} ${d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}`;
};
// .messages' top padding plus .time-gap's top margin (styles.css).
const TOP_GAP = 36;
const NEW = 'new';
const UNREAD_KEY = 'chats.unread';
type Outcome = 'ready' | 'failed';
// No answer at all (the question is still last), or a reply that opens by saying it has none:
// laptop-backend's "nothing found" text, or the model's own wording of it.
const NO_ANSWER = /^(I (couldn[’']t|could not|cannot|can[’']t) find|I (do not|don[’']t) have (any )?information)/i;
const outcomeOf = (last?: Shown): Outcome =>
  !last || last.role !== 'assistant' || NO_ANSWER.test(last.content)
    ? 'failed' : 'ready';
const POLL_PENDING_MS = 3000;
// Whether the server is still writing an answer in that chat (not guessed from the messages: an
// answer can take many minutes, and one lost in a restart never comes).
const isAnswering = async (chatId: string) => !!(await api.chats()).find(c => c.id === chatId)?.answering;

// Open WebUI, the stack's other chat app (same authentik account), through Caddy's HTTPS. Caddy
// serves `localhost` and the LAN host, not 127.0.0.1.
const OPEN_WEBUI_URL = `https://${location.hostname === '127.0.0.1' ? 'localhost' : location.hostname}:8444/`;

// Ollama names without a tag mean :latest (laptop-backend's chat_service._with_tag).
const withTag = (name: string) => (name.includes(':') ? name : name + ':latest');

// Start-page suggestions: one click asks them in a new chat.
const SUGGESTIONS = [
  { icon: '📰', text: "What are today's top news headlines in India?" },
  { icon: '📈', text: 'How did the Sensex and Nifty close today?' },
  { icon: '🌦️', text: "What's the weather forecast for Ahmedabad this week?" },
  { icon: '📄', text: 'Summarise the documents I added to this chat.' },
  { icon: '🍲', text: 'Suggest a quick vegetarian dinner recipe for four people.' },
  { icon: '✉️', text: 'Help me write a polite leave application to my manager.' },
];

// The market data signal ("BUY: …"), coloured in answers.
const withSignals = (text: string) =>
  text.split(/\b(BUY|HOLD|SELL)(?=:)/).map((part, i) => (i % 2 ? <b key={i} className={`signal ${part.toLowerCase()}`}>{part}</b> : part));

// URLs and source numbers ("[2]") the model writes in an answer, as links; [n] is the n-th web source.
const withLinks = (text: string, sources: { url: string }[] = []) =>
  text.split(/(https?:\/\/[^\s()<>\[\]]*[^\s()<>\[\].,;:!?'"]|\[\d{1,2}\])/).map((part, i) => {
    if (i % 2 === 0) return <Fragment key={i}>{withSignals(part)}</Fragment>;
    const url = part.startsWith('[') ? sources[Number(part.slice(1, -1)) - 1]?.url : part;
    if (!url || !/^https?:/i.test(url)) return part;
    // Escaped for CodeQL (js/xss-through-dom); escapes already in the address are kept.
    const href = encodeURI(url).replace(/%25([0-9a-f]{2})/gi, '%$1');
    return <a key={i} href={href} target="_blank" rel="noreferrer" title={url}>{part}</a>;
  });

// Same rule as laptop-backend's send_message: a new chat is named after its first question.
const titleFrom = (text: string) => (text.length > 60 ? text.slice(0, 57).trimEnd() + '…' : text);

export default function ChatScreen({ user, notice, onSignOut, onSessionExpired }: Props) {
  const [status, setStatus] = useState(notice);
  const [models, setModels] = useState<string[]>(['llama3.2']);
  const [model, setModel] = useState('llama3.2');
  const [chat, setChat] = useState<Chat | null>(null);
  // The sidebar's search box; results (null = not searching) replace Recent chats.
  const [search, setSearch] = useState('');
  const [results, setResults] = useState<SearchResult[] | null>(null);
  useEffect(() => {
    const q = search.trim();
    if (!q || !user) { setResults(null); return; }
    let stale = false;
    const timer = setTimeout(() => {
      api.search(q).then(r => { if (!stale) setResults(r); }).catch(err => { if (!stale) fail('Search failed: ', err); });
    }, 300);
    return () => { stale = true; clearTimeout(timer); };
  }, [search, user?.id]);
  const [messages, setMessages] = useState<Shown[]>([]);
  const [input, setInput] = useState('');
  // ↑/↓ in the message box step through the open chat's questions, as in a terminal (nothing in a
  // new chat). `recall`: the one shown (null = not stepping) and what was typed.
  const recall = useRef<{ at: number; draft: string } | null>(null);
  // Earlier versions kept a list of all questions in the browser; drop it.
  useEffect(() => { if (user) localStorage.removeItem(`chat.asked.${user.id}`); }, [user?.id]);
  const askedBefore = (): string[] =>
    [...new Set(messages.filter(m => m.role === 'user').map(m => m.content).reverse())].reverse();
  // Chats with an answer on its way from this page (an answer in one chat doesn't lock the others);
  // NEW while a new chat is being created for its first question.
  const [sending, setSending] = useState<string[]>([]);
  const started = (id: string) => setSending(ids => [...ids, id]);
  const finished = (id: string) => setSending(ids => ids.filter(x => x !== id));
  const [view, setView] = useState<View>(() => readRoute().view);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  // Wide screens: ☰ / « hide the sidebar completely (remembered per browser); phones keep the overlay.
  const [sidebarHidden, setSidebarHidden] = useState(() => {
    try { return localStorage.getItem('sidebar.hidden') === '1'; } catch { return false; }
  });
  function toggleSidebar() {
    if (window.matchMedia('(max-width: 760px)').matches) { setSidebarOpen(o => !o); return; }
    setSidebarHidden(h => {
      try { localStorage.setItem('sidebar.hidden', h ? '0' : '1'); } catch { /* storage blocked */ }
      return !h;
    });
  }
  // From laptop-backend's MAX_QUESTIONS_PER_CHAT (0 = no limit); it refuses more with a 409.
  const [maxQuestions, setMaxQuestions] = useState(0);
  // From laptop-backend's MAX_REGENERATIONS (0 = no limit).
  const [maxRegenerations, setMaxRegenerations] = useState(2);
  // The answer being regenerated (shown dimmed until the new one replaces it).
  const [regenerating, setRegenerating] = useState<string | null>(null);
  // The question being edited, by its position in the chat.
  const [editing, setEditing] = useState<{ index: number; text: string } | null>(null);
  useEffect(() => { setEditing(null); recall.current = null; }, [chat?.id]);
  // The open chat's last question is still being answered by an earlier page (see isAnswering).
  const [waiting, setWaiting] = useState(false);
  const busy = sending.includes(chat?.id ?? NEW) || waiting;
  // Chats with an outcome you haven't seen yet (kept per browser), for the sidebar's solid dot:
  // green for an answer, red when there is none.
  const [unread, setUnread] = useState<Record<string, Outcome>>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(UNREAD_KEY) || '{}');
      return Array.isArray(saved) ? {} : saved;
    } catch { return {}; }
  });
  useEffect(() => {
    try { localStorage.setItem(UNREAD_KEY, JSON.stringify(unread)); } catch { /* storage blocked */ }
  }, [unread]);
  // The chat being read: none while another screen is open.
  const reading = useRef<string | null>(null);
  const [soundOn, setSoundOn] = useState(() => {
    try { return localStorage.getItem('sound.off') !== '1'; } catch { return true; }
  });
  const muted = useRef(!soundOn);
  muted.current = !soundOn;
  function toggleSound() {
    try { localStorage.setItem('sound.off', soundOn ? '1' : '0'); } catch { /* storage blocked */ }
    if (!soundOn) { prepareSound(); chime(true); }
    setSoundOn(!soundOn);
  }
  const markUnread = (id: string, outcome: Outcome) => {
    if (reading.current !== id) setUnread(u => ({ ...u, [id]: outcome }));
    // Also when it's the open chat but you're in another tab, window or application.
    if (!muted.current && (reading.current !== id || !document.hasFocus())) chime(outcome === 'ready');
  };
  const read = (id: string) => setUnread(u => {
    if (!u[id]) return u;
    const { [id]: _, ...rest } = u;
    return rest;
  });
  // Answers the server is still writing that this page didn't ask for (after a reload, or from
  // another tab): ask again until they're done, for the sidebar's dot.
  const [chats, setChats] = useState<Chat[]>([]);
  const answeringElsewhere = chats.some(c => c.answering);
  useEffect(() => {
    if (!answeringElsewhere) return;
    const timer = setInterval(() => {
      api.chats()
        .then(list => {
          chats.filter(c => c.answering && !list.find(x => x.id === c.id)?.answering).forEach(c => api.messages(c.id)
            .then(ms => markUnread(c.id, outcomeOf(ms[ms.length - 1])))
            .catch(() => {}));
          setChats(cs => cs.map(c => ({ ...c, answering: list.find(x => x.id === c.id)?.answering })));
        })
        .catch(() => {});
    }, POLL_PENDING_MS);
    return () => clearInterval(timer);
  }, [chats, answeringElsewhere]);
  // The chat on screen now, for answers that arrive after you've moved to another one.
  const shownChat = useRef<string | null>(null);
  shownChat.current = chat?.id ?? null;
  reading.current = view === 'chat' ? shownChat.current : null;
  useEffect(() => {
    if (view === 'chat' && chat) read(chat.id);
  }, [view, chat?.id, unread]);
  // The answers as far as they have arrived, by chat.
  const [streamed, setStreamed] = useState<Record<string, string>>({});
  const partial = (chat && streamed[chat.id]) || '';
  // The step laptop-backend is on, by chat, shown until the answer's text starts.
  const [progress, setProgress] = useState<Record<string, string>>({});
  const step = (chat && progress[chat.id]) || '';
  const report = (chatId: string) => (text: string) => setProgress(p => ({ ...p, [chatId]: text }));
  const receive = (chatId: string) => (text: string) =>
    setStreamed(s => ({ ...s, [chatId]: (s[chatId] ?? '') + text }));
  const forget = (chatId: string) => {
    setStreamed(({ [chatId]: _, ...rest }) => rest);
    setProgress(({ [chatId]: _, ...rest }) => rest);
    finished(chatId);
  };
  // Index of the message just copied, for a short "Copied" confirmation.
  const [copied, setCopied] = useState<number | null>(null);
  // Which version of a regenerated answer is shown (index into earlier versions + the latest);
  // missing = the latest.
  const [versionShown, setVersionShown] = useState<Record<string, number>>({});
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  // Bumped when an embedding finishes, so the Documents list reloads.
  const [docsVersion, setDocsVersion] = useState(0);
  // The open chat's documents, shown as chips above the message box (replaced versions left out).
  const [chatDocs, setChatDocs] = useState<ChatDocument[]>([]);
  useEffect(() => {
    if (!chat || !user) { setChatDocs([]); return; }
    const id = chat.id;
    api.documents()
      .then(all => setChatDocs(all.filter(d => d.chat_id === id && d.status !== 'replaced')))
      .catch(() => setChatDocs([]));
  }, [chat?.id, docsVersion, uploads]);
  // Collections to pick from in the message box; reloaded on the way back to a chat.
  const [collections, setCollections] = useState<Collection[]>([]);
  useEffect(() => {
    if (user && view === 'chat') api.collections().then(setCollections).catch(() => {});
  }, [user?.id, view]);
  const picked = chat?.collection_ids ?? [];
  async function pickCollection(id: string, on: boolean) {
    const target = await ensureChat();
    if (!target) return;
    const ids = on ? [...picked, id] : picked.filter(x => x !== id);
    try {
      const { collection_ids } = await api.setChatCollections(target.id, ids);
      setChat(c => (c && c.id === target.id ? { ...c, collection_ids } : c));
      setChats(cs => cs.map(c => (c.id === target.id ? { ...c, collection_ids } : c)));
    } catch (err) {
      fail('Could not change the collections: ', err);
    }
  }
  const endRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLElement>(null);
  const attachRef = useRef<HTMLInputElement>(null);

  // 📎 in the message box: pick files and upload them straight into this chat (or a new one);
  // the snackbar shows the embedding progress, as for uploads from the Documents screen.
  async function attach(list: FileList | null) {
    const files = Array.from(list ?? []);
    if (attachRef.current) attachRef.current.value = '';
    if (!files.length) return;
    const tooBig = files.find(f => f.size > MAX_BYTES);
    if (tooBig) { fail('', new Error(`${tooBig.name} is larger than 10 MB.`)); return; }
    if (files.length > MAX_FILES) { fail('', new Error(`At most ${MAX_FILES} files at a time.`)); return; }
    const target = await ensureChat();
    if (!target) return;
    const batch = Date.now() + ':';
    const placeholders = files.map((f, i): UploadItem => ({ key: batch + i, filename: f.name, status: 'uploading' }));
    setUploads(items => [...items.filter(i => i.status !== 'ready' && i.status !== 'duplicate'), ...placeholders]);
    try {
      const { documents } = await api.upload(target.id, files);
      setUploads(items => [...items.filter(i => !i.key.startsWith(batch)), ...documents.map(fromUploaded)]);
    } catch (err) {
      setUploads(items => items.filter(i => !i.key.startsWith(batch)));
      fail('Upload failed: ', err);
    }
  }
  // The question to keep at the top of the view (just asked, or the latest one of a chat just
  // opened); its answer then renders below it instead of the view following the end.
  const [anchor, setAnchor] = useState<number | null>(null);
  // Blank space under the thread so a short answer can still sit below a question at the top.
  const [spacer, setSpacer] = useState(0);
  const [showDown, setShowDown] = useState(false);

  function fail(prefix: string, err: unknown) {
    if (err instanceof HttpError && err.status === 401) { onSessionExpired(); return; }
    setStatus(prefix + (err as Error).message);
  }

  useEffect(() => {
    if (!user) return;
    // Fill the model list from Ollama; on failure llama3.2 stays.
    api.models().then(({ default: def, models, max_questions_per_chat, max_regenerations }) => {
      if (max_questions_per_chat !== undefined) setMaxQuestions(max_questions_per_chat);
      if (max_regenerations !== undefined) setMaxRegenerations(max_regenerations);
      if (!models.length) return;
      const wanted = def.includes(':') ? def : def + ':latest';
      setModels(models);
      setModel(models.includes(wanted) ? wanted : models[0]);
    }).catch(err => fail('Could not load the model list: ', err));
    api.chats().then(list => {
      setChats(list);
      // Reopen the chat named in the URL (after a reload or from a link).
      const { chatId } = readRoute();
      const wanted = chatId && list.find(c => c.id === chatId);
      if (wanted) openChat(wanted);
      else if (chatId) history.replaceState(null, '', location.pathname + location.search);
    }).catch(err => fail('Could not load your chats: ', err));
  }, [user?.id]);

  // State → URL. A new screen or chat adds a history entry, so Back returns to the previous one.
  useEffect(() => {
    const want = routeHash(view, chat?.id ?? null);
    const have = location.hash === '#' ? '' : location.hash;
    // While the chat named in the URL is still loading, leave the URL alone.
    const pending = readRoute();
    if (view === 'chat' && !chat && pending.chatId && !chats.length) return;
    if (want !== have) history.pushState(null, '', want || location.pathname + location.search);
  }, [view, chat?.id]);

  // URL → state, for Back/Forward.
  useEffect(() => {
    const onPop = () => {
      const { view: v, chatId } = readRoute();
      if (v === 'chat' && chatId) {
        const c = chats.find(x => x.id === chatId);
        if (c && c.id !== chat?.id) openChat(c);
        return;
      }
      setView(v);
      if (v === 'chat') { setChat(null); setMessages([]); }
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [chats, chat?.id]);

  useEffect(() => {
    if (!waiting || !chat) return;
    const chatId = chat.id;
    const timer = setInterval(async () => {
      try {
        // Asked before the messages, so a finished answer is among them.
        if (!(await isAnswering(chatId))) {
          setMessages(await api.messages(chatId));
          setChats(cs => cs.map(c => (c.id === chatId ? { ...c, answering: false } : c)));
          setWaiting(false);
        }
      } catch { /* try again next time */ }
    }, POLL_PENDING_MS);
    return () => clearInterval(timer);
  }, [waiting, chat?.id]);

  // Follow-up questions for the latest answer, however it reached the page (sent from here, or
  // picked up after a reload). Written after the answer and stored with it; a failure shows nothing.
  const suggestedFor = useRef(new Set<string>());
  useEffect(() => {
    const last = messages[messages.length - 1];
    if (!chat || busy || last?.role !== 'assistant' || !last.id || last.follow_ups?.length) return;
    const key = `${last.id} ${last.created_at}`;
    if (suggestedFor.current.has(key)) return;
    suggestedFor.current.add(key);
    const id = last.id;
    api.suggestions(chat.id)
      .then(follow_ups => setMessages(ms => ms.map(x => (x.id === id ? { ...x, follow_ups } : x))))
      .catch(() => {});
  }, [messages, busy, chat?.id]);

  // No auto-scroll to the end: put the anchored question at the top once, then leave the view
  // alone while the answer renders (the ↓ button jumps to the end).
  useEffect(() => {
    const box = scrollRef.current;
    if (anchor === null || !box) return;
    const el = box.querySelector<HTMLElement>(`[data-index="${anchor}"]`);
    if (!el) return;
    setSpacer(Math.max(0, box.clientHeight - 160));
    // Its time stamp (if it has one) stays in view, as far below the top bar as at the top of a chat.
    const stamped = el.previousElementSibling?.classList.contains('time-gap') ? el.previousElementSibling as HTMLElement : el;
    requestAnimationFrame(() => box.scrollTo({ top: stamped.offsetTop - TOP_GAP, behavior: 'smooth' }));
  }, [anchor]);

  function updateDown() {
    const box = scrollRef.current, end = endRef.current;
    if (!box || !end) return;
    setShowDown(end.offsetTop - (box.scrollTop + box.clientHeight) > 40);
  }
  useEffect(updateDown, [messages, busy, spacer, partial]);

  function scrollToEnd() {
    const box = scrollRef.current, end = endRef.current;
    if (box && end) box.scrollTo({ top: end.offsetTop - box.clientHeight + 24, behavior: 'smooth' });
  }

  // "New chat" only clears the screen; the chat is created with the first message (or the first
  // documents), so empty chats don't pile up in the history.
  function newChat() {
    setWaiting(false);
    setAnchor(null);
    setStatus('');
    setChat(null);
    setMessages([]);
    setView('chat');
    setSidebarOpen(false);
  }

  // Deletes the open chat with its messages and documents (laptop-backend DELETE /chats/{id}).
  async function deleteChat() {
    if (!chat || busy) return;
    if (!confirm(`Delete “${chat.title}”? It moves to 🗑 Deleted with its messages and documents, where you can restore it for 30 days.`)) return;
    try {
      await api.deleteChat(chat.id);
      const id = chat.id;
      setChats(cs => cs.filter(c => c.id !== id));
      setDocsVersion(v => v + 1);
      newChat();
    } catch (err) {
      fail('Could not delete the chat: ', err);
    }
  }

  // ✕ on a chip: deletes that document from the chat (laptop-backend DELETE /documents/{id}).
  async function removeAttachment(d: ChatDocument) {
    if (!confirm(`Remove “${d.filename}” from this chat?`)) return;
    try {
      await api.deleteDocument(d.id);
      setChatDocs(ds => ds.filter(x => x.id !== d.id));
      setDocsVersion(v => v + 1);
    } catch (err) {
      fail('Could not remove the file: ', err);
    }
  }

  async function openChat(c: Chat) {
    setStatus('');
    setView('chat');
    setSidebarOpen(false);
    try {
      const answering = await isAnswering(c.id);
      const list = await api.messages(c.id);
      setMessages(list);
      const lastQuestion = list.map(m => m.role).lastIndexOf('user');
      setAnchor(null);
      requestAnimationFrame(() => setAnchor(lastQuestion >= 0 ? lastQuestion : null));
      setWaiting(!sending.includes(c.id) && answering);
      // For the sidebar's dot.
      setChats(cs => cs.map(x => (x.id === c.id ? { ...x, answering } : x)));
      setChat(c);
      // The picker shows the chat's model; a change applies from the next question.
      setModel(withTag(c.model_id));
    } catch (err) {
      fail('Could not open the chat: ', err);
    }
  }

  async function ensureChat(): Promise<Chat | null> {
    if (chat) return chat;
    try {
      const created = await api.createChat(model);
      setChats(cs => [created, ...cs]);
      setChat(created);
      return created;
    } catch (err) {
      fail('Failed to create chat: ', err);
      return null;
    }
  }

  async function send(e?: FormEvent) {
    e?.preventDefault();
    await ask(input.trim());
  }

  async function ask(content: string) {
    if (!content || busy || chatFull) return;
    setStatus('');
    recall.current = null;
    prepareSound();
    if (!chat) started(NEW);
    const target = await ensureChat();
    finished(NEW);
    if (!target) return;
    started(target.id);
    shownChat.current = target.id;
    const first = messages.length === 0;
    setInput('');
    setAnchor(messages.length);
    setMessages(m => [...m, { role: 'user', content, created_at: new Date().toISOString() }]);
    if (first) {
      const renamed = { ...target, title: titleFrom(content) };
      setChat(renamed);
      setChats(cs => cs.map(c => (c.id === target.id ? renamed : c)));
    }
    try {
      const switched = withTag(target.model_id) !== model ? model : undefined;
      const reply = await api.send(target.id, content, switched, receive(target.id), report(target.id));
      if (switched) {
        const updated = { ...target, model_id: switched };
        setChat(c => (c && c.id === target.id ? { ...c, model_id: switched } : c));
        setChats(cs => cs.map(c => (c.id === target.id ? { ...c, ...updated, title: c.title } : c)));
      }
      markUnread(target.id, outcomeOf(reply));
      // Only into its own chat; another one opened meanwhile gets it from the server later.
      if (shownChat.current === target.id) {
        setMessages(m => (m.some(x => x.id === reply.id) ? m : [...m, reply]));
        api.messages(target.id)
          .then(stored => { if (shownChat.current === target.id) setMessages(stored); })
          .catch(() => {});
      }
    } catch (err) {
      markUnread(target.id, 'failed');
      fail('Failed to send message: ', err);
    } finally {
      forget(target.id);
    }
  }

  // Questions copy as typed; answers with their web sources as a numbered list.
  async function copyMessage(m: Shown, index: number) {
    const sources = m.role === 'assistant' && m.web_sources?.length
      ? '\n\nSources:\n' + m.web_sources.map((s, j) => `[${j + 1}] ${s.title ? s.title + ' – ' : ''}${s.url}`).join('\n')
      : '';
    if (await copyText(m.content + sources)) {
      setCopied(index);
      setTimeout(() => setCopied(c => (c === index ? null : c)), 1500);
    } else {
      setStatus('Could not copy to the clipboard.');
    }
  }

  // A new answer to the same question, replacing the latest one in place.
  async function regenerate(m: Shown) {
    if (!chat || !m.id || busy) return;
    setStatus('');
    const chatId = chat.id;
    prepareSound();
    started(chatId);
    setRegenerating(m.id);
    try {
      const reply = await api.regenerate(chat.id, m.id, receive(chat.id), report(chat.id));
      markUnread(chatId, outcomeOf(reply));
      setMessages(ms => ms.map(x => (x.id === m.id ? reply : x)));
      setVersionShown(v => { const { [m.id!]: _, ...rest } = v; return rest; });
    } catch (err) {
      markUnread(chatId, 'failed');
      fail('Could not regenerate the answer: ', err);
    } finally {
      setRegenerating(id => (id === m.id ? null : id));
      forget(chatId);
    }
  }

  // Changes the latest question and answers it again; the old pair stays under ‹ ›.
  async function saveEdit() {
    if (!chat || !editing || busy) return;
    const { index, text } = editing;
    const question = messages[index];
    const content = text.trim();
    if (!content || !question.id) return;
    setEditing(null);
    if (content === question.content) return;
    setStatus('');
    const chatId = chat.id;
    const answer = messages[index + 1];
    recall.current = null;
    prepareSound();
    started(chatId);
    setRegenerating(answer?.id ?? null);
    setMessages(ms => ms.map((x, j) => (j === index ? { ...x, content } : x)));
    try {
      const reply = await api.edit(chatId, question.id, content, receive(chatId), report(chatId));
      markUnread(chatId, outcomeOf(reply));
      setVersionShown(v => { const { [reply.id]: _, ...rest } = v; return rest; });
    } catch (err) {
      markUnread(chatId, 'failed');
      fail('Could not edit the question: ', err);
    } finally {
      // The server has the last word: a stopped edit keeps the old question.
      const stored = await api.messages(chatId).catch(() => null);
      if (stored && shownChat.current === chatId) setMessages(stored);
      setRegenerating(null);
      forget(chatId);
    }
  }

  async function stop() {
    if (!chat) return;
    try {
      await api.stop(chat.id);
    } catch (err) {
      fail('Could not stop the answer: ', err);
    }
  }

  // The first rating is final (the backend refuses changes); Regenerate gives a new, unrated answer.
  async function rate(m: Shown, rating: 1 | -1) {
    if (!chat || !m.id || m.feedback != null) return;
    const next: Feedback = rating;
    setMessages(ms => ms.map(x => (x.id === m.id ? { ...x, feedback: next } : x)));
    try {
      await api.rate(chat.id, m.id, next);
    } catch (err) {
      setMessages(ms => ms.map(x => (x.id === m.id ? { ...x, feedback: m.feedback } : x)));
      fail('Failed to save feedback: ', err);
    }
  }

  const asked = messages.filter(m => m.role === 'user').length;
  const chatFull = maxQuestions > 0 && asked >= maxQuestions && !busy;

  // Enter sends, Shift+Enter adds a line.
  function onComposerKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); return; }
    if ((e.key !== 'ArrowUp' && e.key !== 'ArrowDown') || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return;
    // ↑ starts only with the cursor at the very start, so it still moves between typed lines.
    const box = e.currentTarget;
    if (!recall.current && (e.key !== 'ArrowUp' || box.selectionStart !== 0 || box.selectionEnd !== 0)) return;
    const earlier = askedBefore();
    const at = (recall.current?.at ?? earlier.length) + (e.key === 'ArrowUp' ? -1 : 1);
    if (at < 0 || !earlier.length) return;
    e.preventDefault();
    const draft = recall.current?.draft ?? input;
    recall.current = at < earlier.length ? { at, draft } : null;
    setInput(at < earlier.length ? earlier[at] : draft);
  }

  // A document sits above the message box until a question is sent, then goes with that question:
  // the first one asked after it was uploaded.
  const sentDocs = new Map<number, ChatDocument[]>();
  const pendingDocs: ChatDocument[] = [];
  for (const d of chatDocs) {
    const at = messages.findIndex(m => m.role === 'user' && m.created_at
      && new Date(m.created_at).getTime() >= new Date(d.created_at).getTime());
    if (at < 0) pendingDocs.push(d);
    else sentDocs.set(at, [...(sentDocs.get(at) ?? []), d]);
  }
  const chip = (d: ChatDocument) => (
    <span key={d.id} className={'attachment ' + d.status}>
      <a href={documentUrl(d.id)} target="_blank" rel="noreferrer"
        title={d.status === 'failed' ? (d.error ?? 'Failed') : d.filename}>
        {isImage(d.filename)
          ? <img className="attachment-thumb" src={documentUrl(d.id)} alt="" loading="lazy" />
          : <span aria-hidden="true">{fileIcon(d.filename)}</span>}
        <span className="attachment-name">{d.filename}</span>
        {d.status === 'embedding' && <span className="attachment-state">⏳</span>}
        {d.status === 'failed' && <span className="attachment-state">⚠️</span>}
      </a>
      <button type="button" className="attachment-remove" onClick={() => removeAttachment(d)}
        disabled={d.status === 'embedding' || busy}
        aria-label={`Remove ${d.filename}`}
        title={d.status === 'embedding' ? 'Can be removed once it is ready' : 'Remove from this chat'}>✕</button>
    </span>
  );

  return (
    <div className={'layout' + (sidebarOpen ? ' sidebar-open' : '') + (sidebarHidden ? ' sidebar-hidden' : '')}>
      <aside className="sidebar">
        <div className="brand">
          <span>Laptop Dev Chat</span>
          <button type="button" className="sidebar-hide" onClick={toggleSidebar} aria-label="Hide sidebar" title="Hide sidebar">❮</button>
        </div>
        <a href="/" className={'side-action' + (view === 'chat' && !chat ? ' active' : '')}
          onClick={e => { if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey) { e.preventDefault(); newChat(); } }}>
          🏠 Home
        </a>
        <button type="button" className="side-action" onClick={newChat} disabled={!user}>＋ New chat</button>
        <details className="side-group">
          <summary className="side-heading">Management</summary>
          <button type="button" className={'side-action' + (view === 'documents' ? ' active' : '')} disabled={!user}
            onClick={() => { setView('documents'); setSidebarOpen(false); }}>
            📄 Documents
          </button>
          <button type="button" className={'side-action' + (view === 'library' ? ' active' : '')} disabled={!user}
            onClick={() => { setView('library'); setSidebarOpen(false); }}>
            🗂️ All documents
          </button>
          <button type="button" className={'side-action' + (view === 'collections' ? ' active' : '')} disabled={!user}
            onClick={() => { setView('collections'); setSidebarOpen(false); }}>
            📚 Collections
          </button>
          <button type="button" className={'side-action' + (view === 'feedback' ? ' active' : '')} disabled={!user}
            onClick={() => { setView('feedback'); setSidebarOpen(false); }}>
            📊 Feedback
          </button>
          <button type="button" className={'side-action' + (view === 'usage' ? ' active' : '')} disabled={!user}
            onClick={() => { setView('usage'); setSidebarOpen(false); }}>
            📈 My usage
          </button>
          {user?.role === 'admin' && (
            <button type="button" className={'side-action' + (view === 'kpi' ? ' active' : '')}
              onClick={() => { setView('kpi'); setSidebarOpen(false); }}>
              🎯 KPI
            </button>
          )}
          <button type="button" className={'side-action' + (view === 'trash' ? ' active' : '')} disabled={!user}
            onClick={() => { setView('trash'); setSidebarOpen(false); }}>
            🗑 Deleted
          </button>
          <button type="button" className={'side-action' + (view === 'versions' ? ' active' : '')} disabled={!user}
            onClick={() => { setView('versions'); setSidebarOpen(false); }}>
            🕘 Versions
          </button>
          {user?.role === 'admin' && (
            <button type="button" className={'side-action' + (view === 'sessions' ? ' active' : '')}
              onClick={() => { setView('sessions'); setSidebarOpen(false); }}>
              🛡️ Signed-in users
            </button>
          )}
        </details>

        <a className="side-action" href={OPEN_WEBUI_URL} target="_blank" rel="noopener noreferrer"
          title="Open WebUI, in a new tab">💬 Open WebUI ↗</a>

        {user && (
          <input type="search" className="side-search" value={search} onChange={e => setSearch(e.target.value)}
            onKeyDown={e => { if (e.key === 'Escape') setSearch(''); }} placeholder="Search chats" aria-label="Search chats" />
        )}
        <div className="side-heading">{results ? 'Search results' : 'Recent chats'}</div>
        <nav className="history">
          {results ? (
            <>
              {results.length === 0 && <p className="muted">Nothing found.</p>}
              {results.map(r => (
                <button type="button" key={r.chat_id} className={'history-item' + (chat?.id === r.chat_id && view === 'chat' ? ' active' : '')}
                  onClick={() => { const c = chats.find(x => x.id === r.chat_id); if (c) openChat(c); }} title={r.snippet || r.title}>
                  <span>{r.title}</span>
                  {r.snippet && <small>{r.snippet}</small>}
                </button>
              ))}
            </>
          ) : (
            <>
          {!user && <p className="muted">Sign in to see your chats.</p>}
          {user && chats.length === 0 && <p className="muted">No chats yet.</p>}
          {user && chats.map(c => (
            <button type="button" key={c.id}
              className={'history-item' + (chat?.id === c.id && view === 'chat' ? ' active' : '')}
              onClick={() => openChat(c)} title={c.title}>
              <span>{sending.includes(c.id) || c.answering
                ? <i className="chat-dot answering" role="img" aria-label="Answering" title="Answering…" />
                : unread[c.id] === 'failed' ? <i className="chat-dot failed" role="img" aria-label="No answer" title="Could not answer" />
                : unread[c.id] && <i className="chat-dot" role="img" aria-label="Unread answer" title="New answer" />}{c.title}</span>
              <small>{new Date(c.created_at).toLocaleDateString()} · {c.model_id.replace(/:latest$/, '')}</small>
            </button>
          ))}
            </>
          )}
        </nav>

        <div className="account">
          {user ? (
            <>
              <span className="avatar" aria-hidden="true">{initials(user.name)}</span>
              <div className="who"><strong>{user.name}</strong><small>{user.email}</small></div>
              <button type="button" className="icon-button" onClick={toggleSound} aria-pressed={soundOn}
                title={soundOn ? 'Sound on: chime when an answer arrives. Click to mute.' : 'Sound off. Click to turn on.'}
                aria-label="Answer sound">{soundOn ? '🔔' : '🔕'}</button>
              <button type="button" className="icon-button" onClick={onSignOut} title="Sign out" aria-label="Sign out">⎋</button>
            </>
          ) : (
            <a className="signin-link" href={SIGN_IN_URL}><span className="avatar" aria-hidden="true">👤</span> Sign in</a>
          )}
        </div>
      </aside>

      <div className="backdrop" onClick={() => setSidebarOpen(false)} />

      <main className="content">
        <header className="topbar">
          <button type="button" className="menu-toggle" aria-label="Menu" onClick={toggleSidebar}>☰</button>
          {sidebarHidden && (
            <button type="button" className="sidebar-show" onClick={toggleSidebar} aria-label="Show sidebar" title="Show sidebar">❯</button>
          )}
          <span className="title">{view === 'documents' ? 'Documents' : view === 'library' ? 'All documents' : view === 'versions' ? 'Versions' : view === 'sessions' ? 'Signed-in users' : view === 'feedback' ? 'Feedback' : view === 'usage' ? 'My usage' : view === 'kpi' ? 'KPI' : view === 'trash' ? 'Deleted' : view === 'collections' ? 'Collections' : chat ? chat.title : 'New chat'}</span>
          {view === 'chat' && chat && (
            <button type="button" className="icon-button" onClick={deleteChat} disabled={busy}
              aria-label="Delete this chat" title="Delete this chat">🗑</button>
          )}
        </header>

        {status && <p className="status">{status}</p>}

        {!user ? (
          <section className="messages">
            <div className="thread empty">
              <h2>Welcome to Laptop Dev Chat</h2>
              <p className="muted">Sign in with your family account, the same one you use for Open WebUI.</p>
              <a className="button" href={SIGN_IN_URL}>Sign in</a>
            </div>
          </section>
        ) : view === 'documents' ? (
          <DocumentsView chat={chat} ensureChat={ensureChat} onError={fail}
            setUploads={setUploads} reloadKey={docsVersion}
            onBack={() => setView('chat')} />
        ) : view === 'library' ? (
          <LibraryView user={user} onError={fail} reloadKey={docsVersion}
            onOpenChat={id => { const c = chats.find(x => x.id === id); if (c) openChat(c); }} />
        ) : view === 'versions' ? (
          <VersionsView onError={fail} reloadKey={docsVersion}
            onOpenChat={id => { const c = chats.find(x => x.id === id); if (c) openChat(c); }} />
        ) : view === 'sessions' && user.role === 'admin' ? (
          <AdminSessionsView onError={fail} />
        ) : view === 'usage' ? (
          <UsageView onError={fail} />
        ) : view === 'kpi' && user.role === 'admin' ? (
          <UsageView onError={fail} everyone />
        ) : view === 'trash' ? (
          <TrashView onError={fail}
            onChatRestored={async c => {
              try { setChats(await api.chats()); } catch { /* list reloads on the next visit */ }
              setDocsVersion(v => v + 1);
              openChat(c);
            }}
            onDocumentRestored={() => setDocsVersion(v => v + 1)} />
        ) : view === 'collections' ? (
          <CollectionsView onError={fail} />
        ) : view === 'feedback' ? (
          <FeedbackView onError={fail}
            onOpenChat={id => { const c = chats.find(x => x.id === id); if (c) openChat(c); }} />
        ) : (
          <>
            <section className="messages" ref={scrollRef} onScroll={updateDown}>
              <div className="thread">
                {messages.length === 0 && !busy && (
                  <div className="empty home">
                    <h2>How can I help, {user.name.split(' ')[0]}?</h2>
                    <p className="muted">Answers come only from your documents and a web search, with sources.</p>
                    <div className="suggestions">
                      {SUGGESTIONS.map(s => (
                        <button type="button" key={s.text} className="suggestion" onClick={() => ask(s.text)}>
                          <span aria-hidden="true">{s.icon}</span> {s.text}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {messages.map((m, i) => {
                  // A regenerated answer keeps its earlier versions; ‹ › flips between them, and only
                  // the latest can be rated or regenerated (earlier ones have no stored sources).
                  const versions = m.role === 'assistant'
                    ? [...(m.earlier_versions ?? []), { content: m.content, feedback: m.feedback, created_at: m.created_at ?? '' }]
                    : [];
                  const shownIndex = m.id && versionShown[m.id] !== undefined ? versionShown[m.id] : versions.length - 1;
                  const latest = versions.length === 0 || shownIndex === versions.length - 1;
                  // A question shows the wording that the answer version on screen replied to.
                  const reply = m.role === 'user' ? messages[i + 1] : undefined;
                  const replyVersion = reply?.id ? reply.earlier_versions?.[versionShown[reply.id] ?? -1] : undefined;
                  const shown: Shown = replyVersion?.question ? { ...m, content: replyVersion.question }
                    : latest ? m : { ...m, content: versions[shownIndex].content, web_sources: undefined, web_searched: false };
                  const lastQuestion = m.role === 'user' && !messages.slice(i + 1).some(x => x.role === 'user');
                  // Edited: an earlier answer replied to different wording.
                  const edited = !!reply?.earlier_versions?.some(v => v.question && v.question !== m.content);
                  const flip = (to: number) => m.id && setVersionShown(v => ({ ...v, [m.id!]: to }));
                  // A time stamp above the first message and between two messages 30 minutes or more apart.
                  const prev = i > 0 ? messages[i - 1].created_at : undefined;
                  const gap = i === 0 && m.created_at ? Infinity
                    : prev && m.created_at ? new Date(m.created_at).getTime() - new Date(prev).getTime() : 0;
                  return (
                  <Fragment key={i}>
                  {gap >= GAP_MS && (
                    <div className="time-gap" role="separator">
                      {stamp(m.created_at!)}
                    </div>
                  )}
                  <div data-index={i} className={'msg ' + m.role + (m.id && m.id === regenerating && !partial ? ' regenerating' : '') + (latest ? '' : ' earlier')}>
                    {sentDocs.has(i) && (
                      <div className="attachments sent" aria-label="Attached documents">{sentDocs.get(i)!.map(chip)}</div>
                    )}
                    {editing?.index === i ? (
                      <div className="edit-question">
                        <textarea autoFocus aria-label="Edit question" value={editing.text}
                          rows={Math.min(8, editing.text.split('\n').length + 1)}
                          onChange={e => setEditing({ index: i, text: e.target.value })}
                          onKeyDown={e => {
                            if (e.key === 'Escape') setEditing(null);
                            else if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); saveEdit(); }
                          }} />
                        <div>
                          <button type="button" onClick={() => setEditing(null)}>Cancel</button>
                          <button type="button" onClick={saveEdit} disabled={busy || !editing.text.trim()}>Ask again</button>
                        </div>
                      </div>
                    ) : (
                      <div className="bubble">{(t => (m.role === 'assistant' ? withLinks(t, shown.web_sources ?? m.web_sources) : t))(m.id && m.id === regenerating && (partial || shown.content === STOPPED) ? partial : shown.content)}</div>
                    )}
                    {latest && m.chart && !(m.id === regenerating && partial) && <AnswerChartView chart={m.chart} />}
                    {m.id && m.id === regenerating && !partial && step && <div className="sources">{step}</div>}
                    {m.role === 'user' && (
                      <div className="msg-actions">
                        {edited && (
                          <span className="edited" title={replyVersion?.question ? 'Before it was edited' : 'This question was edited'}>
                            ✎ {replyVersion?.question ? 'Earlier wording' : 'Edited'}
                          </span>
                        )}
                        <button type="button" className="copy" onClick={() => copyMessage(shown, i)}
                          title={copied === i ? 'Copied' : 'Copy question'} aria-label="Copy question">{copied === i ? '✓' : '⧉'}</button>
                        {lastQuestion && m.id && editing?.index !== i && (
                          <button type="button" className="copy" disabled={busy}
                            onClick={() => setEditing({ index: i, text: m.content })}
                            title="Edit and ask again" aria-label="Edit question">✎</button>
                        )}
                      </div>
                    )}
                    {latest && !(m.id && m.id === regenerating) && m.web_sources && m.web_sources.length > 0 && (
                      <div className="sources">
                        🔎 Web sources:{' '}
                        {m.web_sources.map((s, j) => (
                          <a key={s.url} href={s.url} target="_blank" rel="noreferrer" title={s.url}>[{j + 1}] {s.title || s.url}</a>
                        ))}
                      </div>
                    )}
                    {latest && !(m.id && m.id === regenerating) && m.web_searched && !m.web_sources?.length && <div className="sources">🔎 Searched the web, nothing found.</div>}
                    {m.role === 'assistant' && m.id && (
                      <div className="feedback">
                        {versions.length > 1 && (
                          <span className="versions" aria-label="Answer versions">
                            <button type="button" onClick={() => flip(shownIndex - 1)} disabled={shownIndex === 0}
                              aria-label="Previous answer" title="Previous answer">‹</button>
                            <small>{shownIndex + 1}/{versions.length}</small>
                            <button type="button" onClick={() => flip(shownIndex + 1)} disabled={latest}
                              aria-label="Next answer" title="Next answer">›</button>
                          </span>
                        )}
                        <button type="button" className="copy" onClick={() => copyMessage(shown, i)}
                          title="Copy answer (with sources)" aria-label="Copy answer">{copied === i ? '✓' : '⧉'}</button>
                        {!latest ? (
                          <span className="earlier-label">
                            Earlier answer{versions[shownIndex].feedback ? ` · rated ${versions[shownIndex].feedback === 1 ? '👍' : '👎'}` : ''}
                          </span>
                        ) : m.feedback == null ? (
                          <>
                            <button type="button" title="Good answer" aria-label="Good answer" onClick={() => rate(m, 1)}>👍</button>
                            <button type="button" title="Bad answer" aria-label="Bad answer" onClick={() => rate(m, -1)}>👎</button>
                          </>
                        ) : (
                          <span className="rated" title="Thanks for your feedback"
                            aria-label={m.feedback === 1 ? 'Rated good' : 'Rated bad'}>{m.feedback === 1 ? '👍' : '👎'}</span>
                        )}
                        {latest && i === messages.length - 1 && (() => {
                          const used = m.regenerations ?? 0;
                          const left = maxRegenerations > 0 ? maxRegenerations - used : Infinity;
                          return (
                            <button type="button" className="regen" onClick={() => regenerate(m)} disabled={busy || left <= 0}
                              title={left <= 0 ? 'No more regenerations for this answer' : left === Infinity ? 'Regenerate' : `Regenerate (${left} left)`}
                              aria-label="Regenerate answer">
                              ↻{maxRegenerations > 0 && <small> {used + 1}/{maxRegenerations + 1}</small>}
                            </button>
                          );
                        })()}
                      </div>
                    )}
                  </div>
                  </Fragment>
                  );
                })}
                {busy && !messages.some(x => x.id === regenerating) && <div className="msg assistant"><div className={'bubble' + (partial ? '' : ' typing')}>{partial || (waiting ? 'Still answering…' : step || 'Thinking…')}</div></div>}
                <div ref={endRef} />
                {anchor !== null && <div aria-hidden="true" style={{ height: spacer }} />}
              </div>
            </section>
            {showDown && (
              <button type="button" className="scroll-down" onClick={scrollToEnd} aria-label="Scroll to the end">↓</button>
            )}
            {chatFull ? (
              <div className="composer chat-full">
                <p className="muted">
                  {maxQuestions === 1 ? 'Each chat answers one question.' : `Each chat answers up to ${maxQuestions} questions.`}{' '}
                  Ask your next one in a new chat.
                </p>
                <button type="button" className="primary" onClick={newChat}>＋ New chat</button>
              </div>
            ) : (
            <form onSubmit={send} className="composer">
              {!busy && !!messages[messages.length - 1]?.follow_ups?.length && (
                <div className="follow-ups" aria-label="Follow-up questions">
                  {messages[messages.length - 1].follow_ups!.map(q => (
                    <button type="button" key={q} className="suggestion" onClick={() => ask(q)}>{q}</button>
                  ))}
                </div>
              )}
              <div className="composer-box">
                {(pendingDocs.length > 0 || uploads.some(u => u.status === 'uploading')) && (
                  <div className="attachments" aria-label="Documents to send">
                    {pendingDocs.map(chip)}
                    {uploads.filter(u => u.status === 'uploading').map(u => (
                      <span key={u.key} className="attachment embedding">
                        <span aria-hidden="true">{fileIcon(u.filename)}</span>
                        <span className="attachment-name">{u.filename}</span>
                        <span className="attachment-state">⏳</span>
                      </span>
                    ))}
                  </div>
                )}
                <textarea rows={1} value={input} disabled={busy} aria-busy={busy}
                  placeholder={busy ? 'Waiting for the answer…' : 'Send a message (Shift+Enter for a new line)'}
                  onChange={e => { recall.current = null; setInput(e.target.value); }} onKeyDown={onComposerKey} autoFocus />
                <div className="composer-row">
                  <button type="button" className="composer-add" disabled={busy || !user}
                    onClick={() => attachRef.current?.click()}
                    aria-label="Add documents" title={chat ? 'Add documents to this chat' : 'Add documents (starts a new chat)'}>＋</button>
                  <input ref={attachRef} type="file" multiple hidden
                    onChange={e => attach(e.target.files)} />
                  {collections.length > 0 && (
                    <details className="collection-picker">
                      <summary title="Also answer from these collections">📚{picked.length > 0 && ` ${picked.length}`}</summary>
                      <div>
                        {collections.map(c => (
                          <label key={c.id}>
                            <input type="checkbox" checked={picked.includes(c.id)} disabled={busy}
                              onChange={e => pickCollection(c.id, e.target.checked)} />
                            {c.name} <small className="muted">({c.documents.length})</small>
                          </label>
                        ))}
                      </div>
                    </details>
                  )}
                  <span className="composer-spacer" />
                  <select className="composer-model" value={model} onChange={e => setModel(e.target.value)} disabled={busy || !user}
                    aria-label="Model" title={chat ? 'Model for the next question in this chat' : 'Model for this chat'}>
                    {(models.includes(model) ? models : [model, ...models]).map(m => (
                      <option key={m} value={m}>{m.startsWith('openrouter/') ? `${m.split('/').pop()} (paid)` : m.replace(/:latest$/, '')}</option>
                    ))}
                  </select>
                  {busy ? (
                    <button type="button" onClick={stop} disabled={!chat} aria-label="Stop" title="Stop answering">■</button>
                  ) : (
                    <button type="submit" disabled={!input.trim()} aria-label="Send">➤</button>
                  )}
                </div>
              </div>
            </form>
            )}
          </>
        )}
      </main>
      <UploadSnackbar items={uploads} setItems={setUploads} onDone={() => setDocsVersion(v => v + 1)} />
    </div>
  );
}
