import fs from 'node:fs/promises';
import { lectureArtifacts } from './courses.js';
import { HttpError, resolveWithin } from './security.js';
import { buildZip } from './student-zip.js';
import { texToText } from './moodle-quiz.js';

/**
 * Per-lecture Word (.docx) export from the lecture-notes source (falls
 * back to slides): \section/\subsection → Heading styles, itemize items →
 * List Bullet paragraphs, other prose → Normal. TikZ/figures become
 * placeholder paragraphs. Hand-built minimal OOXML package, no new
 * dependency; the PDF remains the authoritative rendering.
 */

function xmlEsc(s) {
  return String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&apos;');
}

export function parseBlocks(tex) {
  const raw = String(tex)
    .replace(/(^|[^\\])%.*$/gm, '$1')
    .replace(/\\bibliography\{[^}]*\}/g, ' ')
    .replace(/\\bibliographystyle\{[^}]*\}/g, ' ');
  const clean = (raw.includes('\\begin{document}')
    ? raw.split('\\begin{document}').slice(1).join('\\begin{document}')
    : raw).split('\\end{document}')[0];
  const blocks = [];
  let skippedBlocks = 0;
  let work = clean
    .replace(/\\begin\{tikzpicture\}[\s\S]*?\\end\{tikzpicture\}/g, () => {
      skippedBlocks += 1;
      return '\n[TikZ diagram — see the PDF for the rendered figure]\n';
    })
    .replace(/\\includegraphics(?:\[[^\]]*\])?\{([^{}]*)\}/g, (_all, f) => {
      skippedBlocks += 1;
      return `\n[Figure: ${f} — see the PDF]\n`;
    })
    .replace(/\\(section|subsection|subsubsection|chapter)\*?\s*\{([^{}]*)\}/g, (_m, lvl, title) => {
      const kind = lvl.startsWith('subsub') ? 'H3' : lvl.startsWith('sub') ? 'H2' : 'H1';
      return `\n@@${kind}@@${title}\n`;
    })
    .replace(/\\begin\{(itemize|enumerate|description|columns|column|center|figure|table|tabular|theorem|lemma|definition|proof|block|exampleblock|alertblock|align|gather|equation|array|matrix|pmatrix|bmatrix)\*?\}(?:\[[^\]]*\])?(?:\{[^{}]*\})?/g, '\n')
    .replace(/\\end\{(itemize|enumerate|description|columns|column|center|figure|table|tabular|theorem|lemma|definition|proof|block|exampleblock|alertblock|align|gather|equation|array|matrix|pmatrix|bmatrix)\*?\}/g, '\n')
    .replace(/\\end\{document\}/g, '\n');

  const chunks = work.split(/\\item\b(?:\[[^\]]*\])?/);
  chunks.forEach((chunk, idx) => {
    for (const para of chunk.split(/\n\s*\n/)) {
      const hm = para.match(/@@(H[123])@@([^\n]*)([\s\S]*)/);
      if (hm) {
        const htext = texToText(hm[2]).replace(/\\[a-zA-Z]+/g, ' ').replace(/\s+/g, ' ').trim();
        if (htext) blocks.push({ kind: hm[1].toLowerCase(), text: htext.slice(0, 300) });
        const rest = texToText(hm[3] || '').replace(/\\[a-zA-Z]+/g, ' ').replace(/\s+/g, ' ').trim();
        if (rest) blocks.push({ kind: idx > 0 ? 'bullet' : 'para', text: rest.slice(0, 1200) });
        continue;
      }
      const text = texToText(para).replace(/\\[a-zA-Z]+/g, ' ').replace(/\s+/g, ' ').trim();
      if (!text) continue;
      blocks.push({ kind: idx > 0 ? 'bullet' : 'para', text: text.slice(0, 1200) });
    }
  });
  return { blocks, skippedBlocks };
}

function paraXml(block) {
  if (block.kind === 'h1' || block.kind === 'h2' || block.kind === 'h3') {
    const style = block.kind === 'h1' ? 'Heading1' : block.kind === 'h2' ? 'Heading2' : 'Heading3';
    return `  <w:p><w:pPr><w:pStyle w:val="${style}"/></w:pPr><w:r><w:t xml:space="preserve">${xmlEsc(block.text)}</w:t></w:r></w:p>`;
  }
  if (block.kind === 'bullet') {
    return `  <w:p><w:pPr><w:pStyle w:val="ListBullet"/></w:pPr><w:r><w:t xml:space="preserve">${xmlEsc(block.text)}</w:t></w:r></w:p>`;
  }
  return `  <w:p><w:r><w:t xml:space="preserve">${xmlEsc(block.text)}</w:t></w:r></w:p>`;
}

const STYLES = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:b/><w:sz w:val="32"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/><w:pPr><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:b/><w:sz w:val="28"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/><w:pPr><w:outlineLvl w:val="2"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:b/><w:sz w:val="24"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="ListBullet"><w:name w:val="List Bullet"/><w:basedOn w:val="Normal"/><w:uiPriority w:val="99"/><w:qFormat/><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr><w:ind w:left="360" w:hanging="360"/></w:pPr></w:style>
</w:styles>
`;

const NUMBERING = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:abstractNum w:abstractNumId="0">
    <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr></w:lvl>
  </w:abstractNum>
  <w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>
</w:numbering>
`;

export function buildDocx(title, blocks) {
  const body = blocks.map(paraXml).join('\n');
  const document = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
${body}
    <w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>
  </w:body>
</w:document>
`;
  const contentTypes = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>
`;
  const core = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>${xmlEsc(title)}</dc:title><dc:creator>AcadEng</dc:creator></cp:coreProperties>
`;
  const rels = (inner) => `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n${inner}\n</Relationships>\n`;
  return buildZip([
    { name: '[Content_Types].xml', data: Buffer.from(contentTypes, 'utf8') },
    { name: '_rels/.rels', data: Buffer.from(rels('  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>\n  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'), 'utf8') },
    { name: 'word/document.xml', data: Buffer.from(document, 'utf8') },
    { name: 'word/styles.xml', data: Buffer.from(STYLES, 'utf8') },
    { name: 'word/numbering.xml', data: Buffer.from(NUMBERING, 'utf8') },
    { name: 'word/_rels/document.xml.rels', data: Buffer.from(rels('  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>\n  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>'), 'utf8') },
    { name: 'docProps/core.xml', data: Buffer.from(core, 'utf8') },
  ]);
}

export async function collectDocx(repoRoot, codeRaw, lectureId) {
  const { lectures } = await lectureArtifacts(repoRoot, codeRaw);
  const wanted = String(lectureId || '').trim().toLowerCase();
  const lecture = lectures.find((l) => l.id.toLowerCase() === wanted || String(l.number).toLowerCase() === wanted || String(l.number).padStart(2, '0') === wanted);
  if (!lecture) throw new HttpError(404, `Lecture "${lectureId}" was not found in ${codeRaw}.`);
  const srcRel = (lecture.artifacts?.notes || []).find((p) => /\.tex$/i.test(p))
    || (lecture.artifacts?.slides || []).find((p) => /\.tex$/i.test(p));
  if (!srcRel) throw new HttpError(409, `Lecture ${lecture.id} has no notes or slide source to convert — build materials in step 3 first.`);
  let tex;
  try {
    tex = await fs.readFile(resolveWithin(repoRoot, srcRel), 'utf8');
  } catch {
    throw new HttpError(404, `Source ${srcRel} could not be read.`);
  }
  const { blocks, skippedBlocks } = parseBlocks(tex);
  if (!blocks.length) throw new HttpError(409, `No readable paragraphs parsed from ${srcRel} — nothing to convert.`);
  const title = `${String(codeRaw).toUpperCase()} — ${lecture.title || lecture.id}`;
  return {
    buffer: buildDocx(title, blocks),
    filename: `${String(codeRaw).toUpperCase()}-${lecture.id}.docx`,
    paragraphs: blocks.length,
    skippedBlocks,
  };
}
