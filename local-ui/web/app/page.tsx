import type { Metadata } from 'next';
import './marketing.css';
import MarketingHome from '@/components/marketing/MarketingHome';
import { BETA_LABEL, DOWNLOADS } from '@/lib/marketing';

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL || 'https://acadexa.app'),
  title: `Acadexa ${BETA_LABEL} — Download for macOS & Windows`,
  description:
    'Acadexa Beta is open. Download the local-first academic studio for macOS or Windows, turn one syllabus into a complete, quality-gated course, and share beta feedback. No account required.',
  openGraph: {
    title: `Acadexa ${BETA_LABEL} — The Intelligence Behind Great Teaching.`,
    description: 'One syllabus in. A complete, quality-gated course out. Download the Beta for macOS & Windows and help shape the next build.',
    images: ['/brand/og-image.png'],
    type: 'website',
  },
  twitter: {
    card: 'summary_large_image',
    title: `Acadexa ${BETA_LABEL} — The Intelligence Behind Great Teaching.`,
    description: 'Download Acadexa Beta for macOS & Windows, and share feedback that shapes the next build.',
    images: ['/brand/og-image.png'],
  },
};

/**
 * Marketing homepage for the Acadexa Beta desktop apps (Download + Feedback).
 * The Studio itself lives at /studio (web/app/studio/page.tsx); the desktop
 * app loads /studio directly, so existing installs are unaffected.
 */
export default function BetaHomePage() {
  return <MarketingHome downloads={DOWNLOADS} />;
}
