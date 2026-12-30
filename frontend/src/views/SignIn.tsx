import { useState, type FormEvent } from 'react';
import { BookOpen, Loader2 } from 'lucide-react';
import { createUserWithEmailAndPassword, signInWithEmailAndPassword } from 'firebase/auth';
import { auth } from '../firebase';

// Firebase error codes in plain words.
const ERRORS: Record<string, string> = {
  'auth/email-already-in-use': 'There is already an account with this email.',
  'auth/weak-password': 'Please use a password with at least 6 characters.',
  'auth/invalid-email': 'Please enter a valid email.',
  'auth/invalid-credential': 'The email or password is not right.',
  'auth/too-many-requests': 'Too many tries. Please wait a few minutes.',
  'auth/network-request-failed': 'Could not connect. Check your internet.',
};

function Field({ name, label, type, autoComplete }: {
  name: string; label: string; type: string; autoComplete: string;
}) {
  return (
    <div className="space-y-1">
      <label htmlFor={name} className="text-sm text-zinc-300">{label}</label>
      <input
        id={name} name={name} type={type} autoComplete={autoComplete} required
        className="w-full p-3 bg-zinc-950 border border-zinc-700 rounded-lg focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
      />
    </div>
  );
}

export function SignIn({ onSample, error: sampleError }: { onSample: () => void; error: string | null }) {
  const [registering, setRegistering] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const error = problem ?? sampleError;

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const value = (name: string) => String(form.get(name) ?? '');
    if (registering && value('password') !== value('confirmPassword')) {
      setProblem('The passwords do not match.');
      return;
    }
    if (!auth) {
      setProblem('Sign-in is not set up here. You can still try the sample manual.');
      return;
    }

    setBusy(true);
    setProblem(null);
    try {
      const enter = registering ? createUserWithEmailAndPassword : signInWithEmailAndPassword;
      await enter(auth, value('email'), value('password'));
    } catch (failure) {
      const code = (failure as { code?: string }).code ?? '';
      setProblem(ERRORS[code] ?? 'That did not work. Please try again.');
      setBusy(false);
    }
  };

  return (
    <main className="min-h-dvh bg-zinc-950 flex items-center justify-center p-4 text-zinc-200">
      <div className="bg-zinc-900 border border-white/10 p-6 sm:p-8 rounded-2xl max-w-md w-full">
        <h1 className="flex items-center gap-3 text-2xl font-bold text-white">
          <BookOpen className="w-7 h-7 text-indigo-400" /> DocuMind
        </h1>
        <p className="mt-2 mb-6 text-zinc-400">Ask a PDF manual a question and see the page the answer is on.</p>

        <button onClick={onSample} className="w-full bg-indigo-600 text-white p-3 rounded-lg font-medium hover:bg-indigo-500">
          Try a sample manual
        </button>
        <p className="mt-2 mb-6 text-sm text-zinc-400">No account needed. Sign in to use your own manuals.</p>

        {error && <p role="alert" className="bg-red-500/10 border border-red-500/20 text-red-300 px-4 py-3 rounded-lg mb-4 text-sm">{error}</p>}

        <form onSubmit={submit} className="space-y-4 border-t border-white/10 pt-6">
          <Field name="email" label="Email" type="email" autoComplete="email" />
          <Field name="password" label="Password" type="password" autoComplete={registering ? 'new-password' : 'current-password'} />
          {registering && <Field name="confirmPassword" label="Password again" type="password" autoComplete="new-password" />}
          <button disabled={busy} className="w-full border border-zinc-600 text-white p-3 rounded-lg font-medium hover:bg-white/5 flex justify-center">
            {busy ? <Loader2 className="animate-spin w-6 h-6" aria-label="Working" /> : registering ? 'Create account' : 'Sign in'}
          </button>
        </form>
        <button
          onClick={() => { setProblem(null); setRegistering(!registering); }}
          className="mt-4 py-2 text-sm text-zinc-300 underline hover:text-white"
        >
          {registering ? 'I already have an account' : 'Create an account'}
        </button>
      </div>
    </main>
  );
}
