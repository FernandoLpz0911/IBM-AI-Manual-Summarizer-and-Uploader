import { useRef, useState } from 'react';
import { ArrowLeft } from 'lucide-react';
import type { OpenManual } from '../api';
import { Chat } from './Chat';

/** The page text with the quoted sentence marked. */
function PageText({ text, quote }: { text: string; quote: string | null }) {
  const start = quote ? text.indexOf(quote) : -1;
  if (!quote || start < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, start)}
      <mark className="bg-amber-300 text-zinc-950 rounded px-0.5">{quote}</mark>
      {text.slice(start + quote.length)}
    </>
  );
}

export function Reader({ manual, onBack }: { manual: OpenManual; onBack: () => void }) {
  const pages = useRef<(HTMLElement | null)[]>([]);
  const [shown, setShown] = useState<{ page: number; quote: string | null } | null>(null);

  const show = (page: number, quote: string | null) => {
    setShown({ page, quote });
    pages.current[page]?.scrollIntoView({ block: 'start' });
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col">
      <div className="flex items-center gap-2 px-2 sm:px-4 border-b border-white/10">
        <button onClick={onBack} aria-label="Back" className="p-3 text-zinc-300 hover:text-white"><ArrowLeft size={20} /></button>
        <h1 className="font-semibold text-zinc-100 truncate">{manual.title}</h1>
      </div>
      <div className="flex-1 min-h-0 grid grid-rows-2 lg:grid-rows-1 lg:grid-cols-[11fr_9fr]">
        <section aria-label="Manual" tabIndex={0} className="overflow-y-auto p-4 sm:p-8 border-b lg:border-b-0 lg:border-r border-white/10">
          <div className="max-w-3xl mx-auto space-y-4">
            {manual.content.map((text, page) => (
              <article
                key={page} ref={(element) => { pages.current[page] = element; }}
                className={`scroll-mt-4 p-4 rounded-lg ${shown?.page === page ? 'bg-indigo-500/15' : ''}`}
              >
                <h2 className="mb-1 text-sm text-zinc-400">Page {page + 1}</h2>
                <p className="leading-relaxed text-zinc-200 break-words">
                  {text ? <PageText text={text} quote={shown?.page === page ? shown.quote : null} /> : 'No text on this page.'}
                </p>
              </article>
            ))}
          </div>
        </section>
        <Chat manual={manual} onPage={show} />
      </div>
    </div>
  );
}
