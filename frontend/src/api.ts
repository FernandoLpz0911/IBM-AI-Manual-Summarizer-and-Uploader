import { auth } from './firebase';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export interface Answer {
  answer: string;
  reference_index: number | null;
  quote: string | null;
  closest_pages: number[];
}

export interface PastQuestion extends Answer {
  question: string;
}

export interface Manual {
  id: string;
  title: string;
  summary: string;
  uploadDate: string;
  page_count: number;
  ready: boolean;
}

export interface OpenManual {
  /** Missing for the sample. */
  id?: string;
  title: string;
  content: string[];
  questions: PastQuestion[];
  suggestions: string[];
}

async function call<T>(path: string, body?: object | FormData): Promise<T> {
  const token = await auth?.currentUser?.getIdToken();
  const isForm = body instanceof FormData;
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body && !isForm) headers['Content-Type'] = 'application/json';
  const response = await fetch(`${API_URL}/api/${path}/`, {
    method: body ? 'POST' : 'GET',
    headers,
    body: isForm ? body : body && JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || 'Something went wrong. Please try again.');
  return data;
}

export function messageOf(error: unknown) {
  // fetch throws a TypeError when it cannot reach the server.
  if (error instanceof Error && !(error instanceof TypeError)) return error.message;
  return 'Could not reach the server. Please try again.';
}

export const loadLibrary = () =>
  call<{ documents: Manual[] }>('library').then((data) => data.documents);

export function upload(file: File) {
  const form = new FormData();
  form.append('file', file);
  return call('upload', form);
}

export const deleteManual = (id: string) => call('delete', { doc_id: id });

export async function openManual({ id, title }: Manual): Promise<OpenManual> {
  const data = await call<{ content: string[]; questions: PastQuestion[] }>('doc-content', { doc_id: id });
  return { id, title, ...data, suggestions: [] };
}

export async function openSample(): Promise<OpenManual> {
  const data = await call<{ title: string; content: string[]; suggestions: string[] }>('sample');
  return { ...data, questions: [] };
}

export const ask = (manual: OpenManual, question: string) =>
  manual.id
    ? call<Answer>('chat', { doc_id: manual.id, question })
    : call<Answer>('sample/chat', { question });
