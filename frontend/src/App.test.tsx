import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from './App';

const firebase = vi.hoisted(() => ({
  auth: { currentUser: null as null | { uid: string; email: string; getIdToken: () => Promise<string> } },
  tell: (() => {}) as (user: unknown) => void,
  signIn: vi.fn(),
}));

vi.mock('./firebase', () => ({ auth: firebase.auth }));
vi.mock('firebase/auth', () => ({
  onAuthStateChanged: (_: unknown, listener: (user: unknown) => void) => {
    firebase.tell = listener;
    listener(firebase.auth.currentUser);
    return () => {};
  },
  signInWithEmailAndPassword: firebase.signIn,
  createUserWithEmailAndPassword: vi.fn(),
  signOut: async () => {
    firebase.auth.currentUser = null;
    firebase.tell(null);
  },
}));

const ana = { uid: 'ana', email: 'ana@example.com', getIdToken: async () => 'token' };
const pump = { id: 'p1', title: 'pump.pdf', summary: 'A pump', uploadDate: '2026-12-01T10:00:00Z', page_count: 2, ready: true };
const pages = ['Welcome.', 'Check the valve daily. Wear gloves.'];
const answer = { answer: 'Every day.', reference_index: 1, quote: 'Check the valve daily', closest_pages: [] };

// What the server says for each path. A number stands for an error with that status.
let server: Record<string, unknown>;
let sent: [string, unknown][];

beforeEach(() => {
  firebase.auth.currentUser = null;
  firebase.signIn.mockReset();
  Element.prototype.scrollIntoView = vi.fn();
  sent = [];
  server = {
    library: { documents: [pump] },
    'doc-content': { content: pages, questions: [] },
    sample: { title: 'Sample manual', content: pages, suggestions: ['How often do I check the valve?'] },
    'sample/chat': answer,
    chat: answer,
  };
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    const path = url.split('/api/')[1].replace(/\/$/, '');
    sent.push([path, init]);
    const reply = server[path];
    if (reply instanceof Error) return Response.json({ error: reply.message }, { status: 400 });
    return Response.json(reply);
  });
});
afterEach(cleanup);

test('the sample manual works without an account', async () => {
  const user = userEvent.setup();
  render(<App />);
  await user.click(screen.getByRole('button', { name: 'Try a sample manual' }));
  await user.click(await screen.findByRole('button', { name: 'How often do I check the valve?' }));

  expect(await screen.findByText('Every day.')).toBeTruthy();
  const manual = screen.getByRole('region', { name: 'Manual' });
  expect(within(manual).getByText('Check the valve daily').tagName).toBe('MARK');
  expect(sent.map(([path]) => path)).toEqual(['sample', 'sample/chat']);
});

test('signing in', async () => {
  const user = userEvent.setup();
  render(<App />);
  await user.type(screen.getByLabelText('Email'), 'ana@example.com');
  await user.type(screen.getByLabelText('Password'), 'wrong1');
  firebase.signIn.mockRejectedValueOnce({ code: 'auth/invalid-credential' });
  await user.click(screen.getByRole('button', { name: 'Sign in' }));
  expect(await screen.findByText('The email or password is not right.')).toBeTruthy();

  firebase.signIn.mockImplementationOnce(async () => {
    firebase.auth.currentUser = ana;
    firebase.tell(ana);
  });
  await user.click(screen.getByRole('button', { name: 'Sign in' }));
  expect(await screen.findByRole('button', { name: 'pump.pdf' })).toBeTruthy();
});

describe('signed in', () => {
  beforeEach(() => {
    firebase.auth.currentUser = ana;
  });

  test('an upload that fails says why next to the button', async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole('button', { name: 'pump.pdf' });
    server.upload = new Error('This PDF has no text to read. It may be a scan.');
    await user.upload(screen.getByLabelText('PDF to upload'), new File(['x'], 'scan.pdf', { type: 'application/pdf' }));
    expect((await screen.findByRole('alert')).textContent).toContain('may be a scan');
    expect(screen.getByRole('button', { name: 'Upload a PDF' })).toBeTruthy();
  });

  test('past questions are there, and the page button marks the sentence', async () => {
    const user = userEvent.setup();
    server['doc-content'] = { content: pages, questions: [{ question: 'How often?', ...answer }] };
    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'pump.pdf' }));
    expect(await screen.findByText('How often?')).toBeTruthy();
    expect(document.querySelector('mark')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Show page 2' }));
    expect(document.querySelector('mark')?.textContent).toBe('Check the valve daily');
  });

  test('the daily limit shows as a message in the chat', async () => {
    const user = userEvent.setup();
    server.chat = new Error('You have asked 50 questions today. Please come back tomorrow.');
    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'pump.pdf' }));
    await user.type(await screen.findByLabelText('Your question'), 'One more?{Enter}');
    expect(await screen.findByText(/come back tomorrow/)).toBeTruthy();
  });

  test('a manual is only deleted after asking', async () => {
    const user = userEvent.setup();
    server.delete = { message: 'Deleted' };
    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'Delete pump.pdf' }));
    expect(sent.some(([path]) => path === 'delete')).toBe(false);
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    expect(await screen.findByText(/You have no manuals yet/)).toBeTruthy();
  });

  test('an upload that was cut off cannot be opened', async () => {
    server.library = { documents: [{ ...pump, ready: false }] };
    render(<App />);
    expect((await screen.findByRole('button', { name: 'pump.pdf' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/was cut off/)).toBeTruthy();
  });

  test('signing out clears the open manual', async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'pump.pdf' }));
    await screen.findByRole('region', { name: 'Manual' });
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(await screen.findByRole('button', { name: 'Try a sample manual' })).toBeTruthy();
  });
});
