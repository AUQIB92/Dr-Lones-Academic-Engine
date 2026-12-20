import { lectureArtifacts } from './courses.js';
import { HttpError } from './security.js';
import { buildZip } from './student-zip.js';
import { collectDocx } from './docx-export.js';
import { collectPptx } from './pptx-export.js';

/**
 * Bulk per-lecture exports: one .zip containing every lecture's .docx
 * (or .pptx), for professors who need the whole course in editable
 * formats without 24 individual downloads. Lectures that fail to convert
 * are counted and listed, never silently dropped.
 */

async function collectAll(repoRoot, codeRaw, kind) {
  const code = String(codeRaw).toUpperCase();
  const { lectures } = await lectureArtifacts(repoRoot, codeRaw);
  const collect = kind === 'docx' ? collectDocx : collectPptx;
  const ext = kind === 'docx' ? 'docx' : 'pptx';
  const entries = [];
  const failed = [];
  for (const lecture of lectures) {
    try {
      const out = await collect(repoRoot, codeRaw, lecture.id);
      entries.push({ name: out.filename, data: out.buffer });
    } catch {
      failed.push(lecture.id);
    }
  }
  if (!entries.length) {
    throw new HttpError(409, `No lectures could be converted to ${ext.toUpperCase()} yet — build materials in step 3 first.`);
  }
  const readme = [
    `AcadEng ${ext.toUpperCase()} bundle — ${code}`,
    `Exported ${new Date().toISOString().slice(0, 10)} · ${entries.length} lecture file(s)`,
    '',
    ...entries.map((e) => e.name),
    ...(failed.length ? ['', `Could not convert (${failed.length}): ${failed.join(', ')} — build those lectures in step 3, then re-export.`] : []),
    '',
  ].join('\n');
  entries.sort((a, b) => a.name.localeCompare(b.name));
  entries.unshift({ name: 'README.txt', data: Buffer.from(readme, 'utf8') });
  return {
    buffer: buildZip(entries),
    filename: `${code}-${kind}-all.zip`,
    files: entries.length - 1,
    failed,
  };
}

export const collectDocxAll = (repoRoot, codeRaw) => collectAll(repoRoot, codeRaw, 'docx');
export const collectPptxAll = (repoRoot, codeRaw) => collectAll(repoRoot, codeRaw, 'pptx');
