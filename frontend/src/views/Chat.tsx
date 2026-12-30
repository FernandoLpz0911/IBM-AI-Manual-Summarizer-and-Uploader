import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Send } from 'lucide-react';
import { ask, messageOf, type Answer, type OpenManual } from '../api';

interface Turn {
  question: string;
  answer?: Answer;
  problem?: string;
}

function AnswerBox({ answer, onPage }: { answer: Answer; onPage: (page: number, quote: string | null) => void }) {
  const page = answer.reference_index;
  return (
    <>
      <p>{answer.answer}</p>
      {answer.quote && <blockquote className="mt-3 text-zinc-300 italic">“{answer.quote}”</blockquote>}
      {page !== null && (
        <button onClick={() => onPage(page, answer.quote)} className="mt-3 px-3 py-2 rounded bg-indigo-500/20 text-indigo-200 hover:bg-indigo-500/30">
          Show page {page + 1}
        </button>
      )}
      {answer.closest_pages.length > 0 && (
        <p className="mt-3 text-zinc-300">
          Closest pages:{' '}
          {answer.closest_pages.map((closest) => (
            <button key={closest} onClick={() => onPage(closest, null)} className="px-2 py-2 text-indigo-200 underline">{closest + 1}</button>
          ))}
        </p>
      )}
    </>
  );
}

export function Chat({ manual, onPage }: { manual: OpenManual; onPage: (page: number, quote: string | null) => void }) {
  const [turns, setTurns] = useState<Turn[]>(() =>
    manual.questions.map(({ question, ...answer }) => ({ question, answer })));
  const [draft, setDraft] = useState('');
  const [waiting, setWaiting] = useState(false);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (list.current && turns.length > 0) list.current.scrollTop = list.current.scrollHeight;
  }, [turns]);

  const send = async (text: string) => {
    const question = text.trim();
    if (!question || waiting) return;
    const settle = (result: Partial<Turn>) =>
      setTurns((all) => [...all.slice(0, -1), { question, ...result }]);
    setDraft('');
    setWaiting(true);
    setTurns((all) => [...all, { question }]);
    try {
      const answer = await ask(manual, question);
      settle({ answer });
      if (answer.reference_index !== null) onPage(answer.reference_index, answer.quote);
    } catch (error) {
      settle({ problem: messageOf(error) });
    }
    setWaiting(false);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void send(draft);
  };

  return (
    <section aria-label="Questions" className="flex flex-col min-h-0 bg-zinc-900">
      <div ref={list} aria-live="polite" className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-4">
        {turns.length === 0 && <p className="text-zinc-300">Ask about this manual. Every answer shows the sentence it came from.</p>}
        {turns.length === 0 && manual.suggestions.map((suggestion) => (
          <button key={suggestion} onClick={() => send(suggestion)} className="block w-full text-left px-4 py-3 rounded-lg border border-zinc-700 hover:border-indigo-400">
            {suggestion}
          </button>
        ))}
        {turns.map((turn, index) => (
          <div key={index} className="space-y-3">
            <p className="ml-auto w-fit max-w-[85%] px-4 py-3 rounded-2xl bg-indigo-600 text-white break-words">{turn.question}</p>
            <div className="w-fit max-w-[85%] px-4 py-3 rounded-2xl bg-zinc-800 text-zinc-100 break-words">
              {turn.answer && <AnswerBox answer={turn.answer} onPage={onPage} />}
              {turn.problem && <p className="text-red-300">{turn.problem}</p>}
              {!turn.answer && !turn.problem && <p className="text-zinc-300">Looking through the manual…</p>}
            </div>
          </div>
        ))}
      </div>
      <form onSubmit={submit} className="p-4 border-t border-white/10">
        <div className="flex gap-2">
          <input
            value={draft} onChange={(event) => setDraft(event.target.value)}
            aria-label="Your question" placeholder="Ask a question" maxLength={1000}
            className="flex-1 min-w-0 px-4 py-3 bg-zinc-950 border border-zinc-700 rounded-lg placeholder-zinc-400 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
          />
          <button aria-label="Send" disabled={waiting || !draft.trim()} className="w-12 shrink-0 bg-indigo-600 text-white rounded-lg hover:bg-indigo-500 disabled:opacity-50 flex items-center justify-center">
            <Send size={18} />
          </button>
        </div>
        <p className="mt-2 text-sm text-zinc-400">Check the page before you act on an answer.</p>
      </form>
    </section>
  );
}
