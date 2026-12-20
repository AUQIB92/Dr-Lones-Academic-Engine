'use client';
import { useEffect, useState } from 'react';
import { CircleAlert, CircleCheck, Star } from 'lucide-react';
import { BETA_VERSION, FEEDBACK_EMAIL } from '@/lib/marketing';

type Platform = 'mac' | 'win' | 'linux' | 'unknown';
type Status = { kind: 'idle' } | { kind: 'sending' } | { kind: 'ok' } | { kind: 'err'; message: string };

function detectPlatform(): Platform {
  if (typeof navigator === 'undefined') return 'unknown';
  const uaData = (navigator as Navigator & { userAgentData?: { platform?: string } }).userAgentData;
  const plat = `${uaData?.platform || ''} ${navigator.platform || ''} ${navigator.userAgent || ''}`;
  if (/mac/i.test(plat)) return 'mac';
  if (/win/i.test(plat)) return 'win';
  if (/linux/i.test(plat)) return 'linux';
  return 'unknown';
}

function mailtoHref(name: string, email: string, platform: string, category: string, rating: number | null, message: string) {
  const subject = `AcadEng Beta ${BETA_VERSION} feedback — ${category}`;
  const lines = [
    message,
    '',
    `— ${name || 'Beta user'}${email ? ` (${email})` : ''}`,
    `Platform: ${platform === 'mac' ? 'macOS' : platform === 'win' ? 'Windows' : platform === 'linux' ? 'Linux' : 'unknown'}`,
    `Category: ${category}${rating ? ` · Rating: ${rating}/5` : ''}`,
    `AcadEng Beta ${BETA_VERSION}`,
  ];
  return `mailto:${FEEDBACK_EMAIL}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(lines.join('\n'))}`;
}

export default function FeedbackForm() {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [platform, setPlatform] = useState<Platform>('unknown');
  const [category, setCategory] = useState('Bug report');
  const [rating, setRating] = useState<number | null>(null);
  const [message, setMessage] = useState('');
  const [status, setStatus] = useState<Status>({ kind: 'idle' });

  useEffect(() => { setPlatform(detectPlatform()); }, []);

  const mailto = mailtoHref(name, email, platform, category, rating, message);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (status.kind === 'sending') return;
    setStatus({ kind: 'sending' });
    try {
      const res = await fetch('/api/feedback', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, email, platform, category, rating, message }),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; error?: string };
      if (!res.ok || !data.ok) throw new Error(data.error || 'Feedback could not be sent just now.');
      setStatus({ kind: 'ok' });
      setMessage('');
      setRating(null);
    } catch (err) {
      setStatus({ kind: 'err', message: err instanceof Error ? err.message : 'Feedback could not be sent just now.' });
    }
  }

  return (
    <form className="axm-fb-card" onSubmit={onSubmit}>
      <div className="axm-fb-row">
        <div className="axm-field">
          <label htmlFor="fb-name">Name <span className="opt">(optional)</span></label>
          <input id="fb-name" name="name" autoComplete="name" placeholder="Dr. Jane Smith" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="axm-field">
          <label htmlFor="fb-email">Email <span className="opt">(optional — only for follow-up)</span></label>
          <input id="fb-email" name="email" type="email" autoComplete="email" placeholder="you@university.edu" value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
      </div>
      <div className="axm-fb-row">
        <div className="axm-field">
          <label htmlFor="fb-platform">Platform</label>
          <select id="fb-platform" name="platform" value={platform} onChange={(e) => setPlatform(e.target.value as Platform)}>
            <option value="mac">macOS</option>
            <option value="win">Windows</option>
            <option value="linux">Linux</option>
            <option value="unknown">Not sure / both</option>
          </select>
        </div>
        <div className="axm-field">
          <label htmlFor="fb-category">Type</label>
          <select id="fb-category" name="category" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option>Bug report</option>
            <option>Idea</option>
            <option>Question</option>
            <option>Other</option>
          </select>
        </div>
      </div>
      <div className="axm-field">
        <label id="fb-rating-label">How is the beta working for you? <span className="opt">(optional)</span></label>
        <div className="axm-stars" role="group" aria-labelledby="fb-rating-label">
          {[1, 2, 3, 4, 5].map((n) => (
            <button
              key={n}
              type="button"
              className={rating !== null && rating >= n ? 'on' : ''}
              aria-label={`${n} star${n > 1 ? 's' : ''}`}
              aria-pressed={rating === n}
              onClick={() => setRating(rating === n ? null : n)}
            >
              <Star fill={rating !== null && rating >= n ? 'currentColor' : 'none'} />
            </button>
          ))}
        </div>
      </div>
      <div className="axm-field">
        <label htmlFor="fb-message">Message</label>
        <textarea
          id="fb-message"
          name="message"
          required
          placeholder="What you tried, what happened, and what you expected. Steps and course type help enormously."
          value={message}
          onChange={(e) => setMessage(e.target.value)}
        />
      </div>
      <button type="submit" className="axm-btn axm-btn-primary axm-btn-block" disabled={status.kind === 'sending'}>
        {status.kind === 'sending' ? 'Sending…' : 'Send feedback'}
      </button>
      {status.kind === 'ok' && (
        <div className="axm-fb-status ok" role="status">
          <CircleCheck />
          <span><strong>Received — thank you.</strong> Feedback like this decides what ships in the next beta.</span>
        </div>
      )}
      {status.kind === 'err' && (
        <div className="axm-fb-status err" role="alert">
          <CircleAlert />
          <span>
            {status.message}{' '}
            {message.trim() && <a href={mailto}>Send it by email instead</a>}
          </span>
        </div>
      )}
      {status.kind !== 'ok' && (
        <p className="axm-fb-alt">
          Prefer email? <a href={mailto}>Write to {FEEDBACK_EMAIL}</a> — screenshots can be attached there.
        </p>
      )}
    </form>
  );
}
