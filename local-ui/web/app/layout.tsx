import { BETA_VERSION } from '@/lib/marketing';
import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'AcadEng — The Intelligence Behind Great Teaching.',
  applicationName: 'AcadEng',
  description: 'AcadEng is the local-first academic studio that turns a syllabus into a complete, quality-gated course. No login required — opens directly against your local workspace, with one active course free. Runs on 127.0.0.1; nothing is uploaded.',
};

export const viewport = { themeColor: '#0D3C4B' };

const themeInit = `try{var t=localStorage.getItem('as-theme');if(t==='dark')document.documentElement.classList.add('dark');}catch(e){}`;

const jsonLd = {
  '@context': 'https://schema.org',
  '@type': 'SoftwareApplication',
  name: 'AcadEng',
  alternateName: 'AcadEng Beta',
  applicationCategory: 'EducationalApplication',
  operatingSystem: 'macOS, Windows, Linux',
  description: 'Local-first academic studio that turns a syllabus into a complete, quality-gated course (slides, notes, assignments, labs, exam practice, publishable course hub). Runs entirely on your own machine; nothing is uploaded.',
  url: 'https://acadeng.netlify.app/',
  downloadUrl: 'https://acadeng.netlify.app/downloads/mac',
  softwareVersion: BETA_VERSION,
  isAccessibleForFree: true,
  offers: { '@type': 'Offer', price: '0', priceCurrency: 'USD' },
  author: { '@type': 'Person', name: 'Dr. Auqib Hamid Lone' },
  featureList: 'Research skill library, course clone for new terms, student ZIP + Common Cartridge + Moodle quiz export, NBA accreditation CO-PO drafting, sample course onboarding',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInit }} />
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
