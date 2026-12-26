import fs from 'node:fs/promises';
import path from 'node:path';
import { lectureArtifacts } from './courses.js';

const PATTERNS = [
  // "Hamacher Ch. 8; Stallings Ch. 5 ..., pp. 183-192"
  { kind: 'book-page', re: /(Hamacher|Stallings|Mano|Silberschatz|Patterson\s*(?:&|and)\s*Hennessy|Horowitz[^.\n]{0,30}|CLRS|Tanenbaum|ADD?[^.\n]{0,20})[^\n]{0,90}?(?:pp?\.|pages?)\s*\d+(?:\s*[–-]\s*\d+)?/gi },
  { kind: 'chapter', re: /(?:Ch\.?|Chapter)\s*\d+(?:\.\d+)?(?:\s*§\s*[\d.]+)?[^\n]{0,50}/g },
  { kind: 'page', re: /pp?\.\s*\d+(?:\s*[–-]\s*\d+)?/g },
];

export function extractCitationsFromText(text, sourcePath, occurrences=false) {
  const out = [];
  const seen = new Set();
  const lines = String(text).split('\n');
  lines.forEach((line, idx) => {
    for (const { kind, re } of PATTERNS) {
      re.lastIndex = 0;
      let m;
      while ((m = re.exec(line)) !== null) {
        const citation = m[0].trim().replace(/\s+/g, ' ').slice(0, 160);
        const key = `${kind}|${citation.toLowerCase()}`;
        if ((!occurrences && seen.has(key)) || citation.length < 3) continue;
        seen.add(key);
        out.push({ ...(occurrences ? {column:m.index} : {}), kind, citation, source: sourcePath, line: idx + 1 });
      }
    }
    const citeRe = /\\cite\{([^}]+)\}/g;
    let c;
    while ((c = citeRe.exec(line)) !== null) {
      const citation = `\\cite{${c[1].trim()}}`;
      const key = `bib|${citation.toLowerCase()}`;
      if (!occurrences && seen.has(key)) continue;
      seen.add(key);
      out.push({ ...(occurrences ? {column:c.index} : {}), kind: "bibtex", citation, source: sourcePath, line: idx + 1 });
    }
  });
  return out;
}

/** Citations for one lecture, extracted from its Slides + Notes sources. */
export async function citationsForLecture(repoRoot, courseCode, lectureId) {
  const { lectures } = await lectureArtifacts(repoRoot, courseCode);
  const lecture = lectures.find((l) => l.id === lectureId) || lectures.find((l) => l.slug === lectureId);
  if (!lecture) return { courseCode, lecture: lectureId, citations: [], indexedBooks: await indexedBookStatus(repoRoot, courseCode) };

  const sources = [...(lecture.artifacts.slides || []), ...(lecture.artifacts.notes || [])]
    .filter((p) => /\.(tex|md)$/i.test(p));
  const citations = [];
  for (const rel of sources) {
    try {
      const text = await fs.readFile(path.join(repoRoot, rel), 'utf8');
      citations.push(...extractCitationsFromText(text, rel));
    } catch { /* missing file: skip */ }
  }
  citations.sort((a, b) => a.source.localeCompare(b.source) || a.line - b.line);
  return { courseCode, lecture: lecture.id, title: lecture.title, citations, indexedBooks: await indexedBookStatus(repoRoot, courseCode) };
}

/** Which supporting books have an index.md (chapter → page map)? */
export async function indexedBookStatus(repoRoot, courseCode) {
  const base = path.join(repoRoot, 'master_supporting_docs', courseCode, 'supporting_books');
  let entries = [];
  try { entries = await fs.readdir(base, { withFileTypes: true }); } catch { return []; }
  const out = [];
  for (const e of entries.filter((x) => x.isDirectory())) {
    let indexed = false;
    try { await fs.access(path.join(base, e.name, 'index.md')); indexed = true; } catch { indexed = false; }
    out.push({ book: e.name, indexed });
  }
  return out.sort((a, b) => a.book.localeCompare(b.book));
}
