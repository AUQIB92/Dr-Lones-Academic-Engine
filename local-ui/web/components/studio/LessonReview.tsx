'use client';
import { useRef, useState, useEffect } from 'react';
import { api, postJson } from '@/lib/api';
import { btnGhost, btnPrimary, fieldCls } from '../ui';
type Issue = { problem: string; index: number; excerpt: string; fix: string };
type Claim = {
  id: string;
  source: string;
  line: number;
  citation: string;
  text: string;
  book?: string;
  page: number;
  decision: string;
};
type Review = {
  version: string;
  outputs: { name: string; kind: string; status: string; changed: string[]; edited: boolean }[];
  decks: { name: string; count: number; issues: Issue[] }[];
  claims: Claim[];
  books: string[];
};
type Movie = {
  rel: string;
  version: string;
  token: string;
  candidate: string;
  index: number;
  chapters: { title: string; start: number; end: number }[];
  cues: { start: number; end: number; text: string; speed: number; rows: number; risk: boolean }[];
};
type Lesson = { code: string; lecture: string };
const raw = (p: string) => '/api/file?type=raw&path=' + encodeURIComponent(p);
const endpoint = '/api/lesson-review';
const line = 'border-t border-slate-400/30 py-3 space-y-2 break-words';
const action = 'underline underline-offset-2 font-semibold text-teal-800 dark:text-teal-300';
const err = (e: unknown) => (e instanceof Error ? e.message : 'Check the workspace and try again.');
type Retry = (options: Record<string, string>) => Promise<boolean>;

function Evidence({
  lesson,
  claim,
  books,
  refresh,
}: {
  lesson: Lesson;
  claim: Claim;
  books: string[];
  refresh: () => void;
}) {
  const [book, setBook] = useState(books.includes(claim.book || '') ? claim.book! : books[0]);
  const [page, setPage] = useState(claim.page);
  const [source, setSource] = useState<{ token: string; excerpt: string; rel: string }>();
  const [status, setStatus] = useState('');
  async function check(decision?: string) {
    setStatus('Checking…');
    try {
      const result = await postJson(endpoint, {
        ...lesson,
        book,
        page,
        claim: claim.id,
        decision,
        token: source?.token,
      });
      if (decision) {
        setStatus('Decision saved locally.');
        refresh();
      } else {
        setSource(result);
        setStatus('');
      }
    } catch (e) {
      setStatus(err(e));
    }
  }
  return (
    <details className={line}>
      <summary className="cursor-pointer">
        {claim.decision} · {claim.citation} · line {claim.line}
      </summary>
      <p>{claim.source}</p>
      <blockquote className="whitespace-pre-wrap rounded-lg bg-slate-500/10 p-3">{claim.text}</blockquote>
      {books.length ? (
        <>
          <div className="grid gap-2 sm:grid-cols-2">
            <label>
              Textbook edition
              <select
                className={fieldCls}
                value={book}
                onChange={(e) => {
                  setBook(e.target.value);
                  setSource(undefined);
                }}
              >
                {books.map((b) => (
                  <option key={b}>{b}</option>
                ))}
              </select>
            </label>
            <label>
              PDF page
              <input
                className={fieldCls}
                type="number"
                min={1}
                value={page}
                onChange={(e) => {
                  setPage(+e.target.value);
                  setSource(undefined);
                }}
              />
            </label>
          </div>
          <button type="button" className={btnGhost} onClick={() => check()}>
            Compare with local page
          </button>
          {source && (
            <>
              <p className="max-h-56 overflow-auto whitespace-pre-wrap">
                {source.excerpt || 'No selectable text. Inspect the scanned page.'}
              </p>
              <a className={action} target="_blank" rel="noreferrer" href={raw(source.rel) + '#page=' + page}>
                Inspect original PDF
              </a>
              <div className="flex flex-wrap gap-2">
                {['Supported', 'Disputed', 'Unresolved'].map((d) => (
                  <button key={d} type="button" className={btnGhost} onClick={() => check(d)}>
                    {d}
                  </button>
                ))}
              </div>
            </>
          )}
        </>
      ) : (
        <p>
          Add a textbook as master_supporting_docs/{lesson.code}/supporting_books/&lt;edition&gt;/book.pdf to
          compare evidence.
        </p>
      )}
      <p role="status">{status}</p>
    </details>
  );
}

function MovieReview({ lesson, retry, refresh }: { lesson: Lesson; retry: Retry; refresh: () => void }) {
  const [movie, setMovie] = useState<Movie>(),
    [message, setMessage] = useState(''),
    [index, setIndex] = useState(0),
    [change, setChange] = useState(''),
    [phone, setPhone] = useState(false),
    [preview, setPreview] = useState(false),
    [time, setTime] = useState(0);
  const player = useRef<HTMLVideoElement>(null);
  async function load(replace = false) {
    try {
      setMessage('Checking video…');
      if (replace)
        await postJson(endpoint, {
          ...lesson,
          action: 'replace',
          token: movie?.token,
          version: movie?.version,
        });
      const m = await postJson<Movie>(endpoint, { ...lesson, action: 'inspect' });
      setMovie(m);
      setPreview(!!m.candidate);
      setIndex(m.index);
      setTime(m.chapters[m.index]?.start || 0);
      setMessage(replace ? 'Video saved. The previous MP4 is backed up under .studio/scenes.' : '');
      if (replace) refresh();
    } catch (e) {
      setMessage(err(e));
    }
  }
  const cue = movie?.cues.find((c) => time >= c.start && time < c.end);
  function jump(t: number) {
    setTime(t);
    if (player.current) {
      player.current.pause();
      player.current.currentTime = t;
    }
  }
  return (
    <div className={line}>
      <button type="button" className={btnGhost} onClick={() => load()}>
        Review captions and Manim scenes
      </button>
      <p role="status">{message}</p>
      {movie && (
        <>
          <div className="flex flex-wrap gap-2">
            <button type="button" className={action} onClick={() => setPhone(!phone)}>
              {phone ? 'Full width' : 'Phone width'}
            </button>
            {movie.candidate && (
              <button type="button" className={action} onClick={() => setPreview(!preview)}>
                {preview ? 'Show original' : 'Preview replacement'}
              </button>
            )}
          </div>
          <div className={'relative bg-black ' + (phone ? 'max-w-[360px]' : 'w-full')}>
            <video
              ref={player}
              className="w-full"
              controls
              src={
                raw(preview ? movie.candidate : movie.rel) + '&v=' + (preview ? movie.token : movie.version)
              }
              onLoadedMetadata={(e) => {
                e.currentTarget.currentTime = time;
                for (const track of Array.from(e.currentTarget.textTracks)) track.mode = 'disabled';
              }}
              onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
            />
            {cue && (
              <div
                dir="auto"
                className="pointer-events-none absolute bottom-[16%] left-[5%] w-[90%] whitespace-pre-line text-center text-sm text-white"
              >
                <span className="bg-black/90 px-1">{cue.text}</span>
              </div>
            )}
          </div>
          <p>
            {movie.cues.length} cues · {movie.cues.filter((c) => c.risk).length} flagged. Estimated at 42
            characters per line and 18 per second. Check the actual player and language.
          </p>
          <div className="max-h-40 overflow-auto">
            {[...movie.cues]
              .sort((a, b) => Number(b.risk) - Number(a.risk) || b.speed - a.speed)
              .map((c) => (
                <button
                  type="button"
                  key={c.start}
                  className="block w-full border-b py-2 text-left"
                  onClick={() => jump(c.start + 0.01)}
                >
                  {c.risk ? 'Check · ' : ''}
                  {c.start.toFixed(1)}s · {c.speed} chars/s · {c.text}
                </button>
              ))}
          </div>
          {movie.chapters.length ? (
            <>
              <label>
                Chapter
                <select
                  className={fieldCls}
                  value={index}
                  onChange={(e) => {
                    setIndex(+e.target.value);
                    jump(movie.chapters[+e.target.value].start);
                  }}
                >
                  {movie.chapters.map((c, i) => (
                    <option key={i} value={i}>
                      {i + 1}. {c.title}
                    </option>
                  ))}
                </select>
              </label>
              <button type="button" className={action} onClick={() => jump(movie.chapters[index].start)}>
                Go to chapter start
              </button>
              <label className="block">
                Visual correction
                <input
                  className={fieldCls}
                  placeholder="Move the label above the arrow"
                  value={change}
                  maxLength={800}
                  onChange={(e) => setChange(e.target.value)}
                />
              </label>
              <p>
                The selected runner receives the chapter captions and correction. Only the visuals change. A
                new render replaces the pending preview.
              </p>
              <button
                type="button"
                className={btnGhost}
                disabled={!change.trim()}
                onClick={async () => {
                  if (await retry({ change, index: String(index), version: movie.version })) await load();
                }}
              >
                Render one scene with Manim
              </button>
              {preview && (
                <button className={btnPrimary} type="button" onClick={() => load(true)}>
                  Apply preview for chapter {movie.index + 1}
                </button>
              )}
            </>
          ) : (
            <p>This video needs chapter markers for scene repair.</p>
          )}
        </>
      )}
    </div>
  );
}

export function LessonReview({
  code,
  lecture,
  busy,
  edit,
  select,
  retry,
  nonce,
}: {
  code: string;
  lecture: string;
  busy: boolean;
  edit: (name: string, issue: Issue) => void;
  select: (kinds: string[]) => void;
  retry: Retry;
  nonce: number;
}) {
  const [data, setData] = useState<Review>(),
    [error, setError] = useState(''),
    [known, setKnown] = useState(''),
    [open, setOpen] = useState(false);
  const lesson = { code, lecture };
  async function load(accept?: string) {
    try {
      setError('');
      const args = { ...lesson, known: known.split(/[, ]+/) };
      if (accept) await postJson(endpoint, { ...args, accept, version: data?.version });
      setData(await postJson(endpoint, args));
    } catch (e) {
      setError(err(e));
    }
  }
  useEffect(() => {
    if (open && !busy) void load();
  }, [open, nonce, busy]);
  const protectedKinds = new Set(
    data?.outputs.filter((o) => o.edited || o.status === 'Unknown').map((o) => o.kind),
  );
  const outdated = data?.outputs.filter((o) => o.changed.length && !protectedKinds.has(o.kind)) || [];
  return (
    <details
      className="mt-3 rounded-xl border border-slate-400/30 p-4 text-sm"
      onToggle={(e) => {
        if (e.target === e.currentTarget) setOpen(e.currentTarget.open);
      }}
    >
      <summary className="cursor-pointer font-semibold">
        Review lecture · clarity, sources and affected files
      </summary>
      <fieldset className="min-w-0 space-y-3 py-3" disabled={busy}>
        <p role="alert">{error}</p>
        <label>
          Already familiar terms
          <input
            className={fieldCls}
            placeholder="CPU, RAM"
            value={known}
            onChange={(e) => setKnown(e.target.value)}
          />
        </label>
        <button type="button" className={btnGhost} onClick={() => load()}>
          Run local checks
        </button>
        {data && (
          <>
            {data.decks.map((d) => (
              <div key={d.name} className={line}>
                <strong>
                  {d.count} slides · {d.issues.length} suggestions
                </strong>
                <p>
                  Heuristic checks for first-use abbreviations, dense text, examples and reasoning. Review
                  technical meaning before applying.
                </p>
                {d.issues.map((i, k) => (
                  <details key={k}>
                    <summary className="cursor-pointer">
                      Slide {i.index + 1} · {i.problem}
                    </summary>
                    <p>{i.excerpt}</p>
                    <p>{i.fix}</p>
                    <button type="button" className={action} onClick={() => edit(d.name, i)}>
                      Open slide and review this edit
                    </button>
                  </details>
                ))}
              </div>
            ))}
            <details className={line}>
              <summary className="cursor-pointer font-semibold">
                Source checks · {data.claims.length} references
              </summary>
              <p>
                Compare each passage with its edition. Decisions stay local. PDF text extraction uses Poppler.
              </p>
              {data.claims.map((c) => (
                <Evidence key={c.id} lesson={lesson} claim={c} books={data.books} refresh={() => load()} />
              ))}
            </details>
            <div className={line}>
              <strong>Material history</strong>
              <p>
                Unknown means no build record. Mark a file current only after checking it against its sources.
              </p>
              {data.outputs.map((o) => (
                <div key={o.name} className={line}>
                  <b>
                    {o.status}
                    {o.edited && o.changed.length ? ' · edited locally' : ''}
                  </b>{' '}
                  · {o.name}
                  {o.changed.length > 0 && <p>Changed inputs · {o.changed.join(', ')}</p>}
                  {o.status !== 'Current' && (
                    <button type="button" className={action} onClick={() => load(o.name)}>
                      Mark reviewed
                    </button>
                  )}
                </div>
              ))}
              {outdated.length > 0 && (
                <button
                  className={btnGhost}
                  type="button"
                  onClick={() => select(outdated.map((o) => o.kind))}
                >
                  Select affected materials for rebuild
                </button>
              )}
            </div>
            {data.outputs.some((o) => o.name.endsWith('.mp4')) && (
              <MovieReview lesson={lesson} retry={retry} refresh={() => load()} />
            )}
          </>
        )}
      </fieldset>
    </details>
  );
}
