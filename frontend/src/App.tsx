import React, { useState, useEffect, useRef } from 'react';
import { 
  BookOpen, Upload, LogOut, FileText, 
  Send, Loader2, ChevronRight, Sparkles,
  Bot, Trash2, X
} from 'lucide-react';
import { initializeApp } from 'firebase/app';
import { 
  Auth, getAuth, createUserWithEmailAndPassword, signInWithEmailAndPassword, signOut,
  onAuthStateChanged, updateProfile
} from 'firebase/auth'; 

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
  storageBucket: `${import.meta.env.VITE_FIREBASE_PROJECT_ID}.appspot.com`,
  messagingSenderId: "YOUR_SENDER_ID", 
  appId: "YOUR_APP_ID" 
};

let auth: Auth;
try {
  auth = getAuth(initializeApp(firebaseConfig));
} catch (error) {
  console.error("Firebase Init Error:", error);
}

interface User { uid: string; email: string; name: string; }
interface Message {
  id: string;
  sender: 'user' | 'ai';
  text: string;
  referenceId?: number | null;
  quote?: string | null;
  closestPages?: number[];
}
interface DocumentData {
  id: string;
  title: string;
  ownerId?: string;
  summary: string;
  content: string[];
  uploadDate: string;
  page_count?: number;
  uploading?: boolean;
}

type ViewType = 'login' | 'register' | 'library' | 'document';

// Firebase error codes in plain words.
const AUTH_ERRORS: Record<string, string> = {
  'auth/email-already-in-use': 'There is already an account with this email.',
  'auth/weak-password': 'Please use a password with at least 6 characters.',
  'auth/invalid-email': 'Please enter a valid email.',
  'auth/invalid-credential': 'The email or password is not right.',
  'auth/too-many-requests': 'Too many tries. Please wait a few minutes.',
  'auth/network-request-failed': 'Could not connect. Check your internet.',
};

function authMessage(error: unknown, fallback: string) {
  const code = (error as { code?: string })?.code ?? '';
  return AUTH_ERRORS[code] ?? fallback;
}

async function api<T>(path: string, body?: object | FormData): Promise<T> {
  const token = await auth.currentUser?.getIdToken();
  const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
  const isForm = body instanceof FormData;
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

function messageOf(error: unknown) {
  // fetch throws a TypeError when it cannot reach the server.
  if (error instanceof Error && !(error instanceof TypeError)) return error.message;
  return 'Could not reach the server. Please try again.';
}

function uploadedOn(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(undefined, { dateStyle: 'medium' });
}

/** The page text with the quoted sentence marked. */
function PageText({ text, quote }: { text: string; quote?: string | null }) {
  const start = quote ? text.indexOf(quote) : -1;
  if (!quote || start < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, start)}
      <mark className="bg-indigo-500/40 text-white rounded px-0.5">{quote}</mark>
      {text.slice(start + quote.length)}
    </>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState<ViewType>('login');
  const [documents, setDocuments] = useState<DocumentData[]>([]);
  const [activeDoc, setActiveDoc] = useState<DocumentData | null>(null);
  const [loading, setLoading] = useState(false);
  const [docLoading, setDocLoading] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [checkingUser, setCheckingUser] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  
  const [chatInput, setChatInput] = useState('');
  const [chatMessages, setChatMessages] = useState<Message[]>([]);
  const [isTyping, setIsTyping] = useState(false);
  
  const chatContainerRef = useRef<HTMLDivElement>(null);
  const pageRefs = useRef<(HTMLDivElement | null)[]>([]);
  // Answers can arrive after another document was opened.
  const openDocId = useRef<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (chatContainerRef.current) {
      chatContainerRef.current.scrollTop = chatContainerRef.current.scrollHeight;
    }
  }, [chatMessages, isTyping]);

  // Firebase remembers the sign-in, so a refresh keeps you in.
  useEffect(() => {
    if (!auth) {
      setCheckingUser(false);
      return;
    }
    return onAuthStateChanged(auth, (account) => {
      setCheckingUser(false);
      if (account) {
        const email = account.email || '';
        setUser({ uid: account.uid, email, name: account.displayName || email });
        setView('library');
      } else {
        openDocId.current = null;
        setUser(null);
        setDocuments([]);
        setActiveDoc(null);
        setChatMessages([]);
        setView('login');
      }
    });
  }, []);

  const userId = user?.uid;
  useEffect(() => {
    if (userId) fetchLibrary();
  }, [userId]);

  const fetchLibrary = async () => {
    try {
      const data = await api<{ documents: DocumentData[] }>('library');
      setDocuments(data.documents);
    } catch (error) {
      setNotice(messageOf(error));
    }
  };

  const handleDocumentClick = async (doc: DocumentData) => {
    setNotice(null);
    setDocLoading(true);
    try {
      const { content } = await api<{ content: string[] }>('doc-content', { doc_id: doc.id });
      openDocId.current = doc.id;
      setActiveDoc({ ...doc, content });
      setChatMessages([]);
      setIsTyping(false);
      setView('document');
    } catch (error) {
      setNotice(messageOf(error));
    } finally {
      setDocLoading(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    // Lets the same file be picked again after an error.
    e.target.value = '';
    const formData = new FormData();
    formData.append('file', file);

    const tempId = Date.now().toString();
    setNotice(null);
    setDocuments(prev => [
      { id: tempId, title: file.name, summary: 'Uploading...', content: [], uploadDate: 'Just now', uploading: true },
      ...prev,
    ]);
    try {
      await api('upload', formData);
      await fetchLibrary();
    } catch (error) {
      setNotice(messageOf(error));
      setDocuments(prev => prev.filter(d => d.id !== tempId));
    }
  };

  const handleDelete = async (doc: DocumentData) => {
    setConfirmDelete(null);
    try {
      await api('delete', { doc_id: doc.id });
      setDocuments(prev => prev.filter(d => d.id !== doc.id));
    } catch (error) {
      setNotice(messageOf(error));
    }
  };

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    const question = chatInput.trim();
    if (!question || !activeDoc) return;
    const isOpen = () => openDocId.current === activeDoc.id;
    const addMessage = (message: Omit<Message, 'id'>) =>
      setChatMessages(prev => [...prev, { ...message, id: String(prev.length) }]);

    addMessage({ sender: 'user', text: question });
    setChatInput('');
    setIsTyping(true);
    try {
      const data = await api<{
        answer: string;
        reference_index: number | null;
        quote: string | null;
        closest_pages: number[];
      }>('chat', { question, doc_id: activeDoc.id });
      if (isOpen()) addMessage({
        sender: 'ai',
        text: data.answer,
        referenceId: data.reference_index,
        quote: data.quote,
        closestPages: data.closest_pages,
      });
    } catch (error) {
      if (isOpen()) addMessage({ sender: 'ai', text: messageOf(error) });
    } finally {
      if (isOpen()) setIsTyping(false);
    }
  };

  const handleLogin = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setLoading(true);
    setAuthError(null);

    const formData = new FormData(e.currentTarget);
    const email = formData.get('email') as string;
    const password = formData.get('password') as string;

    try {
      await signInWithEmailAndPassword(auth, email, password);
    } catch (error) {
        setAuthError(authMessage(error, 'Could not sign you in. Please try again.'));
    } finally { 
        setLoading(false); 
    }
};

  const handleRegister = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setLoading(true);
    setAuthError(null);

    const formData = new FormData(e.currentTarget);
    const email = formData.get('email') as string;
    const password = formData.get('password') as string;
    const confirmPassword = formData.get('confirmPassword') as string;
    const name = formData.get('name') as string;

    if (password !== confirmPassword) {
        setAuthError("Passwords do not match");
        setLoading(false);
        return;
    }

    try {
      const cred = await createUserWithEmailAndPassword(auth, email, password);
      await updateProfile(cred.user, { displayName: name });
      setUser({ uid: cred.user.uid, email, name });
    } catch (error) {
        setAuthError(authMessage(error, 'Could not create your account. Please try again.'));
    } finally { 
        setLoading(false); 
    }
};

  const handleLogout = () => signOut(auth).catch((error) => setNotice(messageOf(error)));

  const goToPage = (page: number) => pageRefs.current[page]?.scrollIntoView({ behavior: 'smooth' });

  const renderAuthScreen = () => (
    <div className="min-h-screen bg-zinc-950 flex items-center justify-center p-4 text-zinc-200">
      <div className="absolute inset-0 bg-[url('https://grainy-gradients.vercel.app/noise.svg')] opacity-20 pointer-events-none"></div>
      <div className="bg-zinc-900/50 backdrop-blur-xl border border-white/5 p-8 rounded-2xl shadow-2xl max-w-md w-full relative z-10">
        <div className="flex justify-center mb-6">
          <div className="p-3 bg-indigo-500/10 rounded-xl">
            <BookOpen className="w-8 h-8 text-indigo-400" />
          </div>
        </div>
        <h1 className="text-3xl font-bold text-center mb-2 text-white">DocuMind AI</h1>
        <p className="text-center text-zinc-500 mb-8 text-sm">Your intelligent document companion</p>
        
        {authError && (
          <div className="bg-red-500/10 border border-red-500/20 text-red-400 px-4 py-3 rounded-lg mb-6 text-sm text-center">
            {authError}
          </div>
        )}

        <form onSubmit={view === 'login' ? handleLogin : handleRegister} className="space-y-4">
          {view === 'register' && (
            <div className="space-y-1">
              <label htmlFor="name" className="text-xs font-medium text-zinc-400 ml-1">Full Name</label>
              <input id="name" name="name" className="w-full p-3 bg-zinc-950/50 border border-zinc-800 rounded-lg focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-all" required />
            </div>
          )}
          <div className="space-y-1">
            <label htmlFor="email" className="text-xs font-medium text-zinc-400 ml-1">Email Address</label>
            <input id="email" name="email" type="email" className="w-full p-3 bg-zinc-950/50 border border-zinc-800 rounded-lg focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-all" required />
          </div>
          <div className="space-y-1">
            <label htmlFor="password" className="text-xs font-medium text-zinc-400 ml-1">Password</label>
            <input id="password" name="password" type="password" className="w-full p-3 bg-zinc-950/50 border border-zinc-800 rounded-lg focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-all" required />
          </div>
          {view === 'register' && (
             <div className="space-y-1">
             <label htmlFor="confirmPassword" className="text-xs font-medium text-zinc-400 ml-1">Confirm Password</label>
             <input id="confirmPassword" name="confirmPassword" type="password" className="w-full p-3 bg-zinc-950/50 border border-zinc-800 rounded-lg focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-all" required />
           </div>
          )}
          <button disabled={loading} className="w-full bg-gradient-to-r from-indigo-600 to-violet-600 text-white p-3 rounded-lg font-medium hover:opacity-90 transition-opacity flex justify-center items-center">
            {loading ? <Loader2 className="animate-spin w-5 h-5"/> : (view === 'login' ? "Sign In" : "Create Account")}
          </button>
        </form>
        
        <div className="mt-6 text-center pt-6 border-t border-white/5">
          <button onClick={() => { setAuthError(null); setView(view === 'login' ? 'register' : 'login'); }} className="text-zinc-400 text-sm hover:text-indigo-400 transition-colors">
            {view === 'login' ? "Don't have an account? Sign up" : 'Already have an account? Log in'}
          </button>
        </div>
      </div>
    </div>
  );

  const renderLibrary = () => (
    <div className="p-6 md:p-12 flex-1 min-h-0 overflow-y-auto bg-zinc-950">
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-12 gap-4">
        <div>
            <h2 className="text-3xl font-bold text-white mb-2">Library</h2>
            <p className="text-zinc-400">Manage and analyze your technical documentation.</p>
        </div>
        <input type="file" ref={fileInputRef} onChange={handleFileUpload} accept="application/pdf" className="hidden" />
        <button onClick={() => fileInputRef.current?.click()} className="bg-white text-zinc-950 px-6 py-3 rounded-lg flex items-center gap-2 font-semibold hover:bg-zinc-200 transition-colors shadow-lg shadow-zinc-900/50">
          <Upload size={18} /> Upload PDF
        </button>
      </div>
      
      {docLoading && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50">
            <div className="bg-zinc-900 border border-white/10 p-6 rounded-xl shadow-2xl flex flex-col items-center gap-4">
                <Loader2 className="animate-spin text-indigo-500 w-8 h-8"/> 
                <span className="text-zinc-300">Processing Document...</span>
            </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        {documents.length === 0 ? (
            <div className="col-span-full flex flex-col items-center justify-center py-20 border-2 border-dashed border-zinc-800 rounded-2xl bg-zinc-900/20">
                <div className="w-16 h-16 bg-zinc-800/50 rounded-full flex items-center justify-center mb-4">
                    <Upload className="text-zinc-600 w-8 h-8" />
                </div>
                <p className="text-zinc-500 font-medium">No documents found</p>
                <p className="text-zinc-600 text-sm mt-1">Upload a PDF to get started</p>
            </div>
        ) : (
            documents.map(doc => (
            <div key={doc.id} className="group bg-zinc-900/50 border border-white/5 p-6 rounded-2xl hover:border-indigo-500/50 hover:bg-zinc-900 transition-all relative overflow-hidden">
                <div className="absolute inset-0 bg-gradient-to-br from-indigo-500/5 to-transparent opacity-0 group-hover:opacity-100 transition-opacity"></div>
                <div className="flex items-start justify-between mb-4 relative z-10">
                    <div className="p-3 bg-zinc-800 rounded-lg group-hover:bg-indigo-500/20 group-hover:text-indigo-400 transition-colors text-zinc-400">
                        <FileText className="w-6 h-6" />
                    </div>
                    {doc.page_count && <span className="text-xs font-mono text-zinc-500 bg-zinc-950 px-2 py-1 rounded border border-zinc-800">{doc.page_count} PG</span>}
                </div>
                <h3 className="font-bold text-zinc-100 mb-2 truncate text-lg">
                    <button disabled={doc.uploading} onClick={() => handleDocumentClick(doc)} className="after:absolute after:inset-0 after:z-10 max-w-full truncate text-left">{doc.title}</button>
                </h3>
                <p className="text-zinc-500 text-sm line-clamp-2 relative z-10 leading-relaxed">{doc.summary}</p>
                <div className="mt-6 text-xs text-zinc-500 flex items-center justify-between gap-2 min-h-8">
                    {uploadedOn(doc.uploadDate)}
                    {!doc.uploading && confirmDelete !== doc.id && (
                        <button onClick={() => setConfirmDelete(doc.id)} aria-label={`Delete ${doc.title}`} className="relative z-20 p-2 -m-2 hover:text-red-400">
                            <Trash2 size={16} />
                        </button>
                    )}
                    {confirmDelete === doc.id && (
                        <span className="relative z-20 flex gap-2">
                            <button onClick={() => setConfirmDelete(null)} className="px-2 py-1.5 rounded text-zinc-300 hover:bg-white/5">Keep</button>
                            <button onClick={() => handleDelete(doc)} className="px-2 py-1.5 rounded bg-red-600 text-white hover:bg-red-500">Delete</button>
                        </span>
                    )}
                </div>
            </div>
            ))
        )}
      </div>
    </div>
  );

  if (checkingUser) {
    return (
      <div className="min-h-screen bg-zinc-950 flex items-center justify-center" role="status" aria-label="Loading">
        <Loader2 className="animate-spin text-indigo-500 w-8 h-8" />
      </div>
    );
  }

  if (!user) return renderAuthScreen();

  return (
    <div className="min-h-screen bg-zinc-950 flex font-sans text-zinc-200">
      <aside className="w-64 bg-zinc-950 border-r border-white/5 hidden md:flex flex-col fixed h-full z-20">
        <div className="p-6">
          <div className="flex items-center gap-3 text-white font-bold text-xl tracking-tight">
            <div className="bg-indigo-600 p-1.5 rounded-lg">
                <BookOpen className="w-5 h-5 text-white" /> 
            </div>
            DocuMind
          </div>
        </div>
        
        <nav className="flex-1 px-3 py-4 space-y-1">
          <button onClick={() => setView('library')} className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-all ${view === 'library' ? 'bg-white/5 text-white' : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5'}`}>
            <BookOpen size={18} /> Library
          </button>
        </nav>

        <div className="p-4 border-t border-white/5">
            <div className="flex items-center gap-3 p-2 rounded-xl bg-zinc-900/50 border border-white/5">
                <div className="w-8 h-8 bg-gradient-to-br from-indigo-500 to-purple-600 rounded-lg flex items-center justify-center text-white font-bold text-xs shadow-lg">
                    {user.name.charAt(0)}
                </div>
                <div className="flex-1 overflow-hidden">
                    <p className="text-xs font-medium text-white truncate">{user.name}</p>
                    <p className="text-[10px] text-zinc-500 truncate">{user.email}</p>
                </div>
                <button onClick={handleLogout} aria-label="Sign out" className="text-zinc-500 hover:text-red-400 transition-colors p-1">
                    <LogOut size={16} />
                </button>
            </div>
        </div>
      </aside>

      <main className="flex-1 min-w-0 md:ml-64 h-dvh overflow-hidden flex flex-col">
        <header className="md:hidden flex items-center justify-between px-4 py-2 border-b border-white/5">
          <button onClick={() => setView('library')} className="flex items-center gap-2 py-2 font-bold text-white">
            <BookOpen className="w-5 h-5 text-indigo-400" /> DocuMind
          </button>
          <button onClick={handleLogout} className="flex items-center gap-2 py-2 text-sm text-zinc-300">
            <LogOut size={16} /> Sign out
          </button>
        </header>

        {notice && (
          <div role="alert" className="flex items-center justify-between gap-4 bg-red-500/10 border-b border-red-500/20 text-red-300 px-4 py-2 text-sm">
            {notice}
            <button onClick={() => setNotice(null)} aria-label="Dismiss" className="p-2"><X size={16} /></button>
          </div>
        )}

        {view === 'library' && renderLibrary()}
        
        {view === 'document' && activeDoc && (
          <div className="flex flex-1 min-h-0 flex-col lg:flex-row">
            
            <div className="w-full lg:w-[55%] h-1/2 lg:h-full flex flex-col border-b lg:border-b-0 lg:border-r border-white/5 bg-zinc-950 relative">
                <div className="h-16 flex items-center justify-between px-6 border-b border-white/5 bg-zinc-950/80 backdrop-blur-md sticky top-0 z-10">
                     <div className="flex items-center gap-4 overflow-hidden">
                        <button onClick={() => setView('library')} aria-label="Back to library" className="text-zinc-500 hover:text-white transition-colors">
                            <ChevronRight className="rotate-180 w-5 h-5"/> 
                        </button>
                        <h1 className="font-semibold text-zinc-200 truncate">{activeDoc.title}</h1>
                     </div>
                </div>

                <div className="flex-1 overflow-y-auto p-6 lg:p-12 scroll-smooth">
                    <div className="max-w-3xl mx-auto space-y-6">
                        {activeDoc.content.map((paragraph, i) => {
                            const reference = [...chatMessages].reverse().find(m => m.referenceId === i);
                            const isReferenced = reference !== undefined;
                            return (
                                <div key={i} ref={el => { pageRefs.current[i] = el; }} className={`relative transition-all duration-500 ${isReferenced ? 'bg-indigo-500/10 p-4 -mx-4 rounded-lg' : ''}`}>
                                    <span className="block mb-1 text-xs text-zinc-500 select-none">Page {i + 1}</span>
                                    <p className={`text-lg leading-relaxed ${isReferenced ? 'text-indigo-100' : 'text-zinc-300'}`}>
                                        <PageText text={paragraph} quote={reference?.quote} />
                                    </p>
                                </div>
                            )
                        })}
                    </div>
                </div>
            </div>

            <div className="w-full lg:w-[45%] h-1/2 lg:h-full flex flex-col bg-zinc-900">
              <div className="h-16 px-6 border-b border-white/5 flex items-center justify-between bg-zinc-900">
                  <h3 className="font-bold text-zinc-200 flex items-center gap-2">
                      <Sparkles className="text-indigo-500 w-4 h-4" /> AI Assistant
                  </h3>
                  <span className="text-xs text-zinc-500 bg-zinc-950 px-2 py-1 rounded-full border border-white/5">IBM Granite</span>
              </div>
              
              <div ref={chatContainerRef} className="flex-1 overflow-y-auto p-6 space-y-6">
                {chatMessages.length === 0 && (
                    <div className="h-full flex flex-col items-center justify-center text-zinc-500 opacity-50">
                        <Bot className="w-12 h-12 mb-4" />
                        <p>Ask questions about this document</p>
                    </div>
                )}
                {chatMessages.map((msg) => (
                  <div key={msg.id} className={`flex w-full ${msg.sender === 'user' ? 'justify-end' : 'justify-start'}`}>
                    <div className={`max-w-[85%] p-4 rounded-2xl text-sm leading-relaxed shadow-md ${
                        msg.sender === 'user' 
                        ? 'bg-indigo-600 text-white rounded-br-sm' 
                        : 'bg-zinc-800 border border-white/5 text-zinc-200 rounded-bl-sm'
                    }`}>
                      <p>{msg.text}</p>
                      {msg.quote && (
                          <blockquote className="mt-3 text-zinc-400 italic">“{msg.quote}”</blockquote>
                      )}
                      {msg.closestPages && msg.closestPages.length > 0 && (
                          <p className="mt-3 text-xs text-zinc-400">
                              Closest pages:{' '}
                              {msg.closestPages.map((page) => (
                                  <button key={page} onClick={() => goToPage(page)} className="px-2 py-1.5 text-indigo-300 underline">{page + 1}</button>
                              ))}
                          </p>
                      )}
                      {msg.referenceId !== undefined && msg.referenceId !== null && (
                          <button 
                            onClick={() => goToPage(msg.referenceId!)}
                            className="mt-3 flex items-center gap-2 text-xs font-medium text-indigo-300 bg-indigo-500/10 px-2 py-1.5 rounded hover:bg-indigo-500/20 transition-colors w-fit"
                          >
                              <BookOpen size={12}/> Page {msg.referenceId + 1}
                          </button>
                      )}
                    </div>
                  </div>
                ))}
                {isTyping && (
                    <div className="flex justify-start w-full">
                        <div className="bg-zinc-800 border border-white/5 p-4 rounded-2xl rounded-bl-sm shadow-sm flex gap-1">
                            <span className="w-2 h-2 bg-zinc-500 rounded-full animate-bounce"></span>
                            <span className="w-2 h-2 bg-zinc-500 rounded-full animate-bounce [animation-delay:0.2s]"></span>
                            <span className="w-2 h-2 bg-zinc-500 rounded-full animate-bounce [animation-delay:0.4s]"></span>
                        </div>
                    </div>
                )}
              </div>

              <div className="p-4 bg-zinc-900 border-t border-white/5">
                <form onSubmit={handleSendMessage} className="relative">
                  <input 
                    value={chatInput} 
                    onChange={(e) => setChatInput(e.target.value)} 
                    aria-label="Your question"
                    maxLength={1000}
                    placeholder="Ask something about the document..." 
                    className="w-full pl-4 pr-12 py-4 bg-zinc-950 border border-zinc-800 rounded-xl outline-none text-zinc-200 placeholder-zinc-600 focus:border-indigo-500/50 focus:ring-1 focus:ring-indigo-500/50 transition-all shadow-inner" 
                  />
                  <button 
                    type="submit"
                    aria-label="Send"
                    disabled={isTyping || !chatInput} 
                    className="absolute right-2 top-2 bottom-2 aspect-square bg-indigo-600 text-white rounded-lg hover:bg-indigo-500 disabled:opacity-50 disabled:hover:bg-indigo-600 flex items-center justify-center transition-colors shadow-lg shadow-indigo-900/20"
                  >
                      <Send size={18} />
                  </button>
                </form>
                <div className="text-center mt-2">
                    <p className="text-xs text-zinc-500">Answers come only from this manual. Check the quoted page before you act on one.</p>
                </div>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
