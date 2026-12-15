import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Studio — Acadexa',
  description:
    'The Acadexa Studio: turn a syllabus into a complete, quality-gated course, locally on your machine. No login — opens straight into your local workspace.',
};

export default function StudioLayout({ children }: { children: React.ReactNode }) {
  return children;
}
