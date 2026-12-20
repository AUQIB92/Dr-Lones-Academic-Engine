import fs from 'node:fs/promises';
import { lectureArtifacts } from './courses.js';
import { HttpError, resolveWithin } from './security.js';
import { buildZip } from './student-zip.js';
import { parseBlocks } from './docx-export.js';

/**
 * EPUB 3 ebook export: whole-course (default) or one lecture (?lecture=).
 * Chapters are built from the same notes/slides block parser as the DOCX
 * export (headings, bullets, prose; diagrams as placeholders). Package
 * layout: mimetype FIRST and stored (EPUB requirement), META-INF
 * container, OEBPS with content.opf (manifest+spine), nav.xhtml (EPUB3
 * toc), one XHTML chapter per lecture, EPUBCheck-shaped metadata.
 */

function xmlEsc(s) {
  return String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function chapterXhtml(title, blocks) {
  const inner = blocks.map((b) => {
    if (b.kind === 'h1') return `  <h1>${xmlEsc(b.text)}</h1>`;
    if (b.kind === 'h2') return `  <h2>${xmlEsc(b.text)}</h2>`;
    if (b.kind === 'h3') return `  <h3>${xmlEsc(b.text)}</h3>`;
    if (b.kind === 'bullet') return `  <p class="bullet">• ${xmlEsc(b.text)}</p>`;
    return `  <p>${xmlEsc(b.text)}</p>`;
  }).join('\n');
  return `<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
<head><title>${xmlEsc(title)}</title><link rel="stylesheet" type="text/css" href="style.css"/></head>
<body>
${inner}
</body>
</html>
`;
}

const STYLE = `body { font-family: Georgia, serif; line-height: 1.5; margin: 5%; }
h1 { font-size: 1.4em; } h2 { font-size: 1.2em; } h3 { font-size: 1.05em; }
p.bullet { margin-left: 1.2em; text-indent: -1.2em; }
`;

export async function collectEpub(repoRoot, codeRaw, { lecture: lectureId } = {}) {
  const code = String(codeRaw).toUpperCase();
  const { lectures } = await lectureArtifacts(repoRoot, codeRaw);
  let selected = lectures;
  if (lectureId) {
    const wanted = String(lectureId).trim().toLowerCase();
    const one = lectures.find((l) => l.id.toLowerCase() === wanted || String(l.number).toLowerCase() === wanted || String(l.number).padStart(2, '0') === wanted);
    if (!one) throw new HttpError(404, `Lecture "${lectureId}" was not found in ${codeRaw}.`);
    selected = [one];
  }
  const chapters = [];
  let skippedLectures = 0;
  for (const lecture of selected) {
    const srcRel = (lecture.artifacts?.notes || []).find((p) => /\.tex$/i.test(p))
      || (lecture.artifacts?.slides || []).find((p) => /\.tex$/i.test(p));
    if (!srcRel) { skippedLectures += 1; continue; }
    let tex;
    try {
      tex = await fs.readFile(resolveWithin(repoRoot, srcRel), 'utf8');
    } catch {
      skippedLectures += 1;
      continue;
    }
    const { blocks } = parseBlocks(tex);
    if (!blocks.length) { skippedLectures += 1; continue; }
    chapters.push({ id: lecture.id, title: `${lecture.number} — ${lecture.title || lecture.id}`, blocks });
  }
  if (!chapters.length) {
    throw new HttpError(409, lectureId
      ? `Lecture ${lectureId} has no readable notes/slides source to convert.`
      : 'No lectures with readable notes/slides sources yet — build materials in step 3 first.');
  }

  const uid = `urn:acadeng:${code.toLowerCase()}:${lectureId ? String(lectureId).toLowerCase() : 'course'}`;
  const bookTitle = lectureId ? `${code} — ${chapters[0].title}` : `${code} course notes`;
  const chapterEntries = chapters.map((c, i) => ({
    name: `OEBPS/chapter-${i + 1}.xhtml`,
    data: Buffer.from(chapterXhtml(c.title, c.blocks), 'utf8'),
  }));
  const manifestItems = [
    '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
    '    <item id="css" href="style.css" media-type="text/css"/>',
    ...chapters.map((_, i) => `    <item id="ch-${i + 1}" href="chapter-${i + 1}.xhtml" media-type="application/xhtml+xml"/>`),
  ].join('\n');
  const spineItems = chapters.map((_, i) => `    <itemref idref="ch-${i + 1}"/>`).join('\n');
  const opf = `<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="bookid" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">${xmlEsc(uid)}</dc:identifier>
    <dc:title>${xmlEsc(bookTitle)}</dc:title>
    <dc:language>en</dc:language>
    <meta property="dcterms:modified">${new Date().toISOString().replace(/\.\d+Z$/, 'Z')}</meta>
  </metadata>
  <manifest>
${manifestItems}
  </manifest>
  <spine>
${spineItems}
  </spine>
</package>
`;
  const navItems = chapters.map((c, i) => `        <li><a href="chapter-${i + 1}.xhtml">${xmlEsc(c.title)}</a></li>`).join('\n');
  const nav = `<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en" lang="en">
<head><title>Table of Contents</title></head>
<body>
<nav epub:type="toc">
  <h1>Table of Contents</h1>
  <ol>
${navItems}
  </ol>
</nav>
</body>
</html>
`;
  const container = `<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
`;
  const entries = [
    // mimetype MUST be first and stored uncompressed (buildZip stores all).
    { name: 'mimetype', data: Buffer.from('application/epub+zip', 'utf8') },
    { name: 'META-INF/container.xml', data: Buffer.from(container, 'utf8') },
    { name: 'OEBPS/content.opf', data: Buffer.from(opf, 'utf8') },
    { name: 'OEBPS/nav.xhtml', data: Buffer.from(nav, 'utf8') },
    { name: 'OEBPS/style.css', data: Buffer.from(STYLE, 'utf8') },
    ...chapterEntries,
  ];
  return {
    buffer: buildZip(entries),
    filename: lectureId ? `${code}-${chapters[0].id}.epub` : `${code}-course.epub`,
    chapters: chapters.length,
    skippedLectures,
  };
}
