import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Acadexa — The Intelligence Behind Great Teaching.',
  applicationName: 'Acadexa',
  description: 'Acadexa is the local-first academic studio that turns a syllabus into a complete, quality-gated course. No login required — opens directly against your local workspace, with one active course free. Runs on 127.0.0.1; nothing is uploaded.',
};

export const viewport = { themeColor: '#0D3C4B' };

const themeInit = `try{var t=localStorage.getItem('as-theme');if(t==='dark')document.documentElement.classList.add('dark');}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInit }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
