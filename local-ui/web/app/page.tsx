import type { Metadata } from 'next';
import './marketing.css';
import MarketingHome from '@/components/marketing/MarketingHome';
import { BETA_LABEL, DOWNLOADS } from '@/lib/marketing';

export const metadata: Metadata = {
  // Live deploy: https://acadeng.netlify.app (Netlify project "acadeng").
  // Override with NEXT_PUBLIC_SITE_URL if a custom domain is attached later.
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL || 'https://acadeng.netlify.app'),
  title: `AcadEng ${BETA_LABEL} — Download for Mac, Windows & Linux`,
  description:
    'AcadEng Beta is open. Download the local-first academic studio for macOS or Windows, turn one syllabus into a complete, quality-gated course, and share beta feedback. No account required.',
  openGraph: {
    title: `AcadEng ${BETA_LABEL} — The Intelligence Behind Great Teaching.`,
    description: 'One syllabus in. A complete, quality-gated course out. Download the Beta for macOS, Windows & Linux and help shape the next build.',
    images: ['/brand/og-image.png'],
    type: 'website',
  },
  twitter: {
    card: 'summary_large_image',
    title: `AcadEng ${BETA_LABEL} — The Intelligence Behind Great Teaching.`,
    description: 'Download AcadEng Beta for macOS, Windows & Linux, and share feedback that shapes the next build.',
    images: ['/brand/og-image.png'],
  },
};

/**
 * Marketing homepage for the AcadEng Beta desktop apps (Download + Feedback).
 * The Studio itself lives at /studio (web/app/studio/page.tsx); the desktop
 * app loads /studio directly, so existing installs are unaffected.
 */
export default function BetaHomePage() {
  return <MarketingHome downloads={DOWNLOADS} />;
}
