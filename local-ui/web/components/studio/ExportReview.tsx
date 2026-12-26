'use client';
import { useState } from 'react';
import { api } from '@/lib/api';
import { btnGhost, btnPrimary } from '../ui';
type Quiz = {
  questions: number;
  skipped: number;
  token: string;
  report: {
    items: { source: string; number: string; reason: string }[];
    files: { source: string; reason: string }[];
  };
};
type Slides = { pdf: string; frames: { title: string; risks: string[]; bullets: string[] }[] };
export function ExportReview({
  code,
  lecture,
  kind,
}: {
  code: string;
  lecture?: string;
  kind: 'pptx' | 'moodle-quiz' | 'qti-quiz';
}) {
  const url =
    '/api/courses/' + encodeURIComponent(code) + '/' + kind + '?lecture=' + encodeURIComponent(lecture || '');
  const [slides, setSlides] = useState<Slides>(),
    [quiz, setQuiz] = useState<Quiz>(),
    [status, setStatus] = useState(''),
    [ok, setOk] = useState(false);
  const label = kind === 'pptx' ? 'PowerPoint' : kind === 'qti-quiz' ? 'QTI' : 'Moodle';
  async function load() {
    setOk(false);
    setQuiz(undefined);
    setSlides(undefined);
    setStatus('Checking…');
    try {
      if (kind === 'pptx') setSlides(await api(url + '&mode=review'));
      else setQuiz(await api(url + '&review=1'));
      setStatus('');
    } catch (e) {
      setStatus(e instanceof Error ? e.message : 'Could not check the export.');
    }
  }
  return (
    <details
      className="min-w-0 max-w-full text-sm open:w-full"
      onToggle={(e) => {
        if (e.target === e.currentTarget && e.currentTarget.open) void load();
      }}
    >
      <summary className={btnGhost + ' cursor-pointer'}>Check {label} export</summary>
      <div className="my-2 space-y-3 rounded-xl border border-slate-400/30 p-4">
        <p role="status">{status}</p>
        {quiz && (
          <>
            <strong>
              {quiz.questions} included · {quiz.report.items.length - quiz.questions} excluded ·{' '}
              {quiz.report.files.length} file issues
            </strong>
            <p>Instructor only. Check scores and feedback in the LMS after importing.</p>
            <div className="max-h-60 overflow-auto break-words">
              {quiz.report.files.map((f) => (
                <p key={f.source}>
                  {f.source} · {f.reason}
                </p>
              ))}
              {quiz.report.items.map((q, i) => (
                <p key={i}>
                  {q.source} · Q{q.number} · {q.reason || 'Included'}
                </p>
              ))}
            </div>
            {!!quiz.skipped && !!quiz.questions && (
              <label className="block">
                <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} /> I reviewed
                the omissions and want a partial export
              </label>
            )}
            {!!quiz.questions && (!quiz.skipped || ok) && (
              <a className={btnPrimary} href={url + '&accept=' + quiz.token} download>
                Download {label}
              </a>
            )}
          </>
        )}
        {slides && (
          <>
            <p>
              {slides.frames.length} editable slides · {slides.frames.filter((f) => f.risks.length).length}{' '}
              flagged. Review extracted text against the compiled PDF. Overlays may change page numbering.
            </p>
            <div className="grid min-w-0 gap-2 lg:grid-cols-2">
              {slides.pdf ? (
                <iframe
                  className="h-80 w-full"
                  title="Compiled slide reference"
                  src={'/api/file?type=raw&path=' + encodeURIComponent(slides.pdf)}
                />
              ) : (
                <p>Compile a current PDF to enable comparison and page images.</p>
              )}
              <div className="max-h-80 overflow-auto">
                {slides.frames.map((f, i) => (
                  <details key={i}>
                    <summary className="cursor-pointer">
                      {i + 1}. {f.title} · {f.risks.join(', ') || 'Text preview'}
                    </summary>
                    {f.bullets.map((b, j) => (
                      <p key={j}>{b}</p>
                    ))}
                  </details>
                ))}
              </div>
            </div>
            <a className={btnGhost} href={url} download>
              Editable text with figure placeholders
            </a>
            {slides.pdf && (
              <>
                <p>
                  Page images preserve the PDF layout. Text is not editable or screen-reader accessible.
                  Provide accessible notes separately. Requires Poppler.
                </p>
                <a className={btnPrimary} href={url + '&mode=pages'} download>
                  Download page images as PowerPoint
                </a>
              </>
            )}
          </>
        )}
        <button className={btnGhost} type="button" onClick={load}>
          Check again
        </button>
      </div>
    </details>
  );
}
