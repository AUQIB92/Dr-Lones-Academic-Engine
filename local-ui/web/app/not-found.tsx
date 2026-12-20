import './marketing.css';
import { DOWNLOADS } from '@/lib/marketing';

export default function NotFound() {
  return (
    <main className="axm" style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', padding: '48px 20px' }}>
      <div style={{ maxWidth: 560, textAlign: 'center' }}>
        <p className="axm-eyebrow" style={{ justifyContent: 'center' }}>Error 404 — Page not filed</p>
        <h1 className="axm-h1" style={{ fontSize: 'clamp(2rem, 6vw, 3rem)' }}>This page isn&apos;t in the syllabus.</h1>
        <p className="axm-lede" style={{ marginTop: 16 }}>
          The address you followed doesn&apos;t lead to AcadEng material. Head back to the course homepage,
          or download the Beta and build the course you came for.
        </p>
        <div style={{ display: 'flex', gap: 12, justifyContent: 'center', flexWrap: 'wrap', marginTop: 28 }}>
          <a className="axm-btn axm-btn-primary" href="/">Back to AcadEng home</a>
          <a className="axm-btn axm-btn-secondary" href={DOWNLOADS.mac.url}>Download Beta for macOS</a>
        </div>
        <p style={{ marginTop: 22, fontSize: 13 }}>
          <a className="axm-textlink" href={DOWNLOADS.win.url}>Windows installer</a>
          {' · '}
          <a className="axm-textlink" href={DOWNLOADS.linux.url}>Linux AppImage</a>
          {' · '}
          <a className="axm-textlink" href="https://github.com/AUQIB92/Dr-Lones-Academic-Engine">Source on GitHub</a>
        </p>
      </div>
    </main>
  );
}
