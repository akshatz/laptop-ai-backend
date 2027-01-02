// Every backend call goes through /api, which Vite's server forwards to
// laptop-backend with the prefix stripped. The session is an HttpOnly cookie set by the backend
// after authentik sign-in; same-origin fetches send it automatically.
const BASE = '/api';

export const SIGN_IN_URL = `${BASE}/auth/login`;

export interface User {
  id: string;
  email: string;
  name: string;
  // "admin" sees everyone's documents and feedback.
  role?: string;
  // Minutes without activity before sign-out; 0 = never.
  idle_signout_minutes?: number;
}

export interface Chat {
  id: string;
  title: string;
  model_id: string;
  created_at: string;
  answering?: boolean;
  // Collections this chat also searches.
  collection_ids?: string[] | null;
}

export interface Collection {
  id: string;
  name: string;
  owner_name: string;
  can_edit: boolean;
  documents: { id: string; filename: string }[];
}

export interface SearchResult {
  chat_id: string;
  title: string;
  snippet: string;
}

export interface WebSource {
  title: string;
  url: string;
  published?: string;
}

export type ChartRange = '1d' | '5d' | '1mo' | '3mo' | '6mo' | 'ytd' | '1y' | '5y';

export interface PriceHistory {
  points: { at: string; close: number; high: number | null; low: number | null }[];
  // For 1 day and year to date: what the day's change is measured from.
  previous_close: number | null;
}

// Figures laptop-backend read from an answer's text: labels against one unit.
export interface AnswerChart {
  // One plotly figure per chart type that suits the data, built by laptop-backend.
  views: { type: string; name: string; figure: import('./screens/Plot').Figure }[];
  selected: string;
  note: string | null;
  prefix: string;
  suffix: string;
  // Column names when the answer had a table with several number columns (then points have `values`).
  series?: string[];
  points: { values?: number[]; label: string; low: number | null; high: number | null; base: number | null }[];
}

export interface Message {
  id: string;
  role: string;
  content: string;
  web_searched?: boolean;
  web_sources?: WebSource[];
  // Latest answers only: suggested next questions.
  follow_ups?: string[];
  // Answers only, when they list prices for two or more years.
  chart?: AnswerChart | null;
  // Answers only: 1 = like, -1 = dislike, null = not rated.
  feedback?: Feedback;
  // Answers only: how often this answer was regenerated.
  regenerations?: number;
  // Answers only: the versions Regenerate replaced, oldest first.
  earlier_versions?: { content: string; question?: string | null; feedback?: Feedback; created_at: string }[] | null;
  created_at?: string;
}

export type Feedback = 1 | -1 | null;

export interface UsageReport {
  days: number;
  questions: number;
  answers: number;
  unanswered: number;
  web_searches: number;
  regenerated: number;
  at_limit: number;
  likes: number;
  dislikes: number;
  chats: number;
  documents: number;
  active_users: number;
  by_day: { date: string; questions: number; users: number }[];
  by_model: { model_id: string; answers: number }[];
}

export interface FeedbackItem {
  message_id: string;
  chat_id: string;
  chat_title: string;
  model_id: string;
  user_name: string;
  question: string | null;
  answer: string;
  rating: 1 | -1;
  created_at: string;
}

export interface FeedbackDashboard {
  scope: 'everyone' | 'mine';
  days: number;
  answers: number;
  likes: number;
  dislikes: number;
  by_model: { model_id: string; answers: number; likes: number; dislikes: number }[];
  recent: FeedbackItem[];
}

export interface ChatDocument {
  id: string;
  // Null for other people's documents in the everyone list: their chats stay private (admins
  // get them).
  chat_id: string | null;
  chat_title: string | null;
  filename: string;
  content_type: string;
  size_bytes: number;
  chunks: number;
  version: number;
  // embedding → ready | failed; an older version of the same file becomes replaced.
  status: 'embedding' | 'ready' | 'failed' | 'replaced';
  error: string | null;
  created_at: string;
  owner_id?: string | null;
  owner_name?: string | null;
  // Other people's email: admins only.
  owner_email?: string | null;
  // False for other people's documents in the everyone list.
  mine?: boolean;
  sha256?: string | null;
}

export interface Trash {
  purge_after_days: number;
  chats: { id: string; title: string; model_id: string; created_at: string; deleted_at: string; documents: number }[];
  documents: { id: string; chat_id: string; chat_title: string; filename: string; size_bytes: number;
    version: number; created_at: string; deleted_at: string }[];
}

export interface UploadedDocument {
  id: string;
  filename: string;
  version: number;
  status: 'embedding' | 'duplicate';
}

export interface SignedInSession {
  id: string;
  user_id: string;
  name: string;
  email: string;
  role: string;
  signed_in_at: string;
  last_seen_at: string;
  expires_at: string;
  // Seen in the last 5 minutes.
  active_now: boolean;
  user_agent: string | null;
  is_you: boolean;
  is_current: boolean;
}

export interface IngestResult {
  documents_ingested: number;
  documents: UploadedDocument[];
}

export const documentUrl = (id: string) => `${BASE}/documents/${id}/file`;

export class HttpError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function failed(res: Response): Promise<never> {
  const text = await res.text();
  let detail: unknown = text;
  try { detail = JSON.parse(text).detail ?? text; } catch { /* not JSON */ }
  // A proxy's own error page is HTML: never show it as it is.
  if (typeof detail === 'string' && /^\s*<(!doctype|html)/i.test(detail)) {
    detail = [502, 503, 504].includes(res.status)
      ? 'The server is not reachable right now (it may be restarting).'
      : `The server returned an error (${res.status}).`;
  }
  throw new HttpError(res.status, typeof detail === 'string' ? detail : JSON.stringify(detail));
}

async function request<T>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST'): Promise<T> {
  // FormData (file uploads) goes as multipart; the browser sets its Content-Type.
  const isForm = body instanceof FormData;
  const res = await fetch(BASE + path, {
    method,
    headers: body === undefined || isForm ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  });
  if (!res.ok) await failed(res);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// An answer as it's written (laptop-backend's `?stream=true`): one JSON event per line, `token`
// pieces for onToken, then the stored message.
async function stream(path: string, body: unknown, onToken: (text: string) => void,
  onStatus: (text: string) => void): Promise<Message> {
  const res = await fetch(BASE + path + '?stream=true', {
    method: 'POST',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) await failed(res);
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) throw new Error('The connection was lost. Reload to see the answer.');
    const lines = (buffer + value).split('\n');
    buffer = lines.pop()!;
    for (const line of lines) {
      const event = JSON.parse(line);
      if (event.type === 'token') onToken(event.text);
      else if (event.type === 'status') onStatus(event.text);
      else if (event.type === 'done') return event.message as Message;
      else throw new Error(event.detail);
    }
  }
}

export const api = {
  me: () => request<User>('/auth/me'),
  // `idle`: signed out for inactivity, which also drops Open WebUI's sign-in cookie.
  logout: (idle = false) =>
    request<{ authentik_logout_url: string | null }>(`/auth/logout${idle ? '?idle=true' : ''}`, undefined, 'POST'),
  models: () => request<{ default: string; models: string[]; max_questions_per_chat?: number; max_regenerations?: number }>('/models'),
  chats: () => request<Chat[]>('/chats'),
  search: (q: string) => request<SearchResult[]>(`/search?q=${encodeURIComponent(q)}`),
  createChat: (model_id: string) => request<Chat>('/chats', { model_id }),
  messages: (chatId: string) => request<Message[]>(`/chats/${chatId}/messages`),
  ingest: (chatId: string, texts: string[]) =>
    request<IngestResult>(
      `/chats/${chatId}/documents`, { documents: texts.map(text => ({ text })) }),
  upload: (chatId: string, files: File[]) => {
    const form = new FormData();
    files.forEach(f => form.append('files', f));
    return request<IngestResult>(`/chats/${chatId}/files`, form);
  },
  // The CSV comes back as a file, not JSON.
  recommendStocks: async (file: File) => {
    const form = new FormData();
    form.append('file', file);
    const res = await fetch(BASE + '/stocks/recommendations', { method: 'POST', body: form });
    if (!res.ok) await failed(res);
    return res.blob();
  },
  collections: () => request<Collection[]>('/collections'),
  createCollection: (name: string) => request<Collection>('/collections', { name }),
  deleteCollection: (id: string) => request<void>(`/collections/${id}`, undefined, 'DELETE'),
  setCollectionDocuments: (id: string, document_ids: string[]) =>
    request<Collection>(`/collections/${id}/documents`, { document_ids }, 'PUT'),
  setChatCollections: (chatId: string, collection_ids: string[]) =>
    request<Chat>(`/chats/${chatId}/collections`, { collection_ids }, 'PUT'),
  priceHistory: (symbol: string, range: ChartRange) =>
    request<PriceHistory>(`/market/history?symbol=${encodeURIComponent(symbol)}&range=${range}`),
  adminSessions: () => request<SignedInSession[]>('/admin/sessions'),
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, undefined, 'DELETE'),
  deleteChat: (chatId: string) => request<void>(`/chats/${chatId}`, undefined, 'DELETE'),
  trash: () => request<Trash>('/trash'),
  restoreChat: (chatId: string) => request<Chat>(`/chats/${chatId}/restore`, undefined, 'POST'),
  restoreDocument: (id: string) => request<ChatDocument>(`/documents/${id}/restore`, undefined, 'POST'),
  // Delete for good, from Deleted: removed at once (also from Milvus) instead of after 30 days.
  purgeChat: (chatId: string) => request<void>(`/trash/chats/${chatId}`, undefined, 'DELETE'),
  purgeDocument: (id: string) => request<void>(`/trash/documents/${id}`, undefined, 'DELETE'),
  // Your own documents; `all`: everyone's (documents are visible to every signed-in user).
  documents: (all = false) => request<ChatDocument[]>(all ? '/documents?all=true' : '/documents'),
  // `model`: the chat switches to it (laptop-backend checks it's installed).
  send: (chatId: string, content: string, model: string | undefined, onToken: (text: string) => void,
    onStatus: (text: string) => void) =>
    stream(`/chats/${chatId}/messages`, model ? { content, model } : { content }, onToken, onStatus),
  edit: (chatId: string, messageId: string, content: string, onToken: (text: string) => void,
    onStatus: (text: string) => void) =>
    stream(`/chats/${chatId}/messages/${messageId}/edit`, { content }, onToken, onStatus),
  suggestions: (chatId: string) => request<string[]>(`/chats/${chatId}/suggestions`, undefined, 'POST'),
  stop: (chatId: string) => request<void>(`/chats/${chatId}/stop`, undefined, 'POST'),
  usage: (days: number) => request<UsageReport>(`/usage?days=${days}`),
  kpi: (days: number) => request<UsageReport>(`/admin/kpi?days=${days}`),
  feedback: (days: number) => request<FeedbackDashboard>(`/feedback?days=${days}`),
  regenerate: (chatId: string, messageId: string, onToken: (text: string) => void,
    onStatus: (text: string) => void) =>
    stream(`/chats/${chatId}/messages/${messageId}/regenerate`, undefined, onToken, onStatus),
  rate: (chatId: string, messageId: string, rating: Feedback) =>
    request<Message>(`/chats/${chatId}/messages/${messageId}/feedback`, { rating }, 'PUT'),
};
