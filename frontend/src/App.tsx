import { useEffect, useState } from 'react';
import { BookOpen, Loader2, LogOut } from 'lucide-react';
import { signOut } from 'firebase/auth';
import { messageOf, openSample, type OpenManual } from './api';
import { auth } from './firebase';
import { useAccount } from './useAccount';
import { Library } from './views/Library';
import { Reader } from './views/Reader';
import { SignIn } from './views/SignIn';

export default function App() {
  const { account, checking } = useAccount();
  const [manual, setManual] = useState<OpenManual | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  // Nothing of one account stays on the screen for the next one.
  const accountId = account?.id;
  useEffect(() => setManual(null), [accountId]);

  const trySample = async () => {
    setProblem(null);
    try {
      setManual(await openSample());
    } catch (error) {
      setProblem(messageOf(error));
    }
  };

  if (checking) {
    return (
      <div className="min-h-dvh bg-zinc-950 flex items-center justify-center" role="status" aria-label="Loading">
        <Loader2 className="animate-spin text-indigo-400 w-8 h-8" />
      </div>
    );
  }
  if (!account && !manual) return <SignIn onSample={trySample} error={problem} />;

  const leave = () => setManual(null);
  return (
    <div className="h-dvh bg-zinc-950 text-zinc-200 flex flex-col">
      <header className="flex items-center justify-between gap-4 px-4 border-b border-white/10">
        <button onClick={leave} className="flex items-center gap-2 py-3 font-bold text-white">
          <BookOpen className="w-5 h-5 text-indigo-400" /> DocuMind
        </button>
        {account ? (
          <div className="flex items-center gap-4 min-w-0 text-sm text-zinc-300">
            <span className="hidden sm:block truncate">{account.email}</span>
            <button onClick={() => auth && signOut(auth)} className="flex items-center gap-2 py-3 whitespace-nowrap hover:text-white">
              <LogOut size={16} /> Sign out
            </button>
          </div>
        ) : (
          <button onClick={leave} className="py-3 text-sm text-zinc-300 underline hover:text-white">Sign in</button>
        )}
      </header>
      {problem && <p role="alert" className="bg-red-500/10 text-red-300 px-4 py-3 text-sm">{problem}</p>}
      <main className="flex-1 min-h-0 flex flex-col">
        {manual
          ? <Reader key={manual.id ?? 'sample'} manual={manual} onBack={leave} />
          : <Library onOpen={setManual} onSample={trySample} />}
      </main>
    </div>
  );
}
