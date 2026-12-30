import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { FileText, Loader2, Trash2, Upload } from 'lucide-react';
import { deleteManual, loadLibrary, messageOf, openManual, upload, type Manual, type OpenManual } from '../api';

function uploadedOn(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString(undefined, { dateStyle: 'medium' });
}

function Card({ manual, onOpen, onDelete }: { manual: Manual; onOpen: () => void; onDelete: () => void }) {
  const [asking, setAsking] = useState(false);
  return (
    <li className="relative flex flex-col bg-zinc-900 border border-white/10 p-5 rounded-2xl hover:border-indigo-500/60 focus-within:border-indigo-500/60">
      <h3 className="flex items-start gap-3 font-semibold text-zinc-100">
        <FileText className="w-5 h-5 mt-0.5 shrink-0 text-zinc-400" />
        <button disabled={!manual.ready} onClick={onOpen} className="min-w-0 break-words text-left after:absolute after:inset-0">
          {manual.title}
        </button>
      </h3>
      <p className={`mt-3 flex-1 text-zinc-400 text-sm ${manual.ready ? 'line-clamp-2' : ''}`}>
        {manual.ready ? manual.summary : 'This upload is still running or was cut off. If it stays like this, delete it and upload the file again.'}
      </p>
      <div className="mt-4 text-sm text-zinc-400 flex items-center justify-between gap-2 min-h-10">
        {asking ? (
          <>
            Delete this manual?
            <span className="relative flex gap-2">
              <button onClick={() => setAsking(false)} className="px-3 py-2 rounded text-zinc-200 hover:bg-white/10">Keep</button>
              <button onClick={onDelete} className="px-3 py-2 rounded bg-red-600 text-white hover:bg-red-500">Delete</button>
            </span>
          </>
        ) : (
          <>
            {[`${manual.page_count} ${manual.page_count === 1 ? 'page' : 'pages'}`, uploadedOn(manual.uploadDate)].filter(Boolean).join(', ')}
            <button onClick={() => setAsking(true)} aria-label={`Delete ${manual.title}`} className="relative p-3 -m-3 hover:text-red-300">
              <Trash2 size={18} />
            </button>
          </>
        )}
      </div>
    </li>
  );
}

export function Library({ onOpen, onSample }: { onOpen: (manual: OpenManual) => void; onSample: () => void }) {
  const [manuals, setManuals] = useState<Manual[] | null>(null);
  const [uploading, setUploading] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);

  const attempt = async (work: () => Promise<unknown>) => {
    setProblem(null);
    try {
      await work();
    } catch (error) {
      setProblem(messageOf(error));
    }
  };
  const refresh = async () => setManuals(await loadLibrary());

  useEffect(() => {
    void attempt(refresh);
  }, []);

  const pick = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = ''; // so the same file can be picked again after an error
    if (!file) return;
    setUploading(file.name);
    await attempt(async () => {
      await upload(file);
      await refresh();
    });
    setUploading(null);
  };

  const open = async (manual: Manual) => {
    setOpening(true);
    await attempt(async () => onOpen(await openManual(manual)));
    setOpening(false);
  };

  const remove = (manual: Manual) => attempt(async () => {
    await deleteManual(manual.id);
    setManuals((all) => all && all.filter((other) => other.id !== manual.id));
  });

  return (
    <div className="flex-1 overflow-y-auto p-4 sm:p-8">
      <div className="max-w-5xl mx-auto">
        <div className="flex flex-wrap items-center justify-between gap-4 mb-6">
          <h1 className="text-2xl font-bold text-white">Your manuals</h1>
          <input ref={picker} type="file" accept="application/pdf" onChange={pick} className="hidden" aria-label="PDF to upload" />
          <button
            onClick={() => picker.current?.click()} disabled={uploading !== null}
            className="bg-indigo-600 text-white px-5 py-3 rounded-lg flex items-center gap-2 font-medium hover:bg-indigo-500 disabled:opacity-60"
          >
            {uploading ? <Loader2 size={18} className="animate-spin" /> : <Upload size={18} />}
            {uploading ? 'Uploading' : 'Upload a PDF'}
          </button>
        </div>

        {problem && <p role="alert" className="mb-6 bg-red-500/10 border border-red-500/20 text-red-300 px-4 py-3 rounded-lg text-sm">{problem}</p>}
        <p role="status" className="text-sm text-zinc-400">
          {uploading ? `Reading ${uploading}. A long manual can take a minute.` : opening ? 'Opening the manual.' : ''}
        </p>

        {manuals === null && !problem && <Loader2 className="animate-spin text-indigo-400 w-8 h-8" aria-label="Loading" />}
        {manuals?.length === 0 && !uploading && (
          <div className="border border-dashed border-zinc-700 rounded-2xl px-6 py-12 text-center text-zinc-300">
            <p>You have no manuals yet. PDFs can be up to 20 MB and 500 pages.</p>
            <button onClick={onSample} className="mt-3 py-2 underline hover:text-white">Open the sample manual instead</button>
          </div>
        )}
        <ul className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {manuals?.map((manual) => (
            <Card key={manual.id} manual={manual} onOpen={() => open(manual)} onDelete={() => remove(manual)} />
          ))}
        </ul>
      </div>
    </div>
  );
}
