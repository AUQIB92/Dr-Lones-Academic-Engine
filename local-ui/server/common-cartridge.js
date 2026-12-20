import fs from 'node:fs/promises';
import { publishPlan } from './courses.js';
import { HttpError, resolveWithin } from './security.js';
import { buildZip } from './student-zip.js';

/**
 * Common Cartridge 1.1 export for LMS import (Moodle, Canvas, Blackboard):
 * an imsmanifest.xml with one web-content resource per lecture (an HTML
 * page linking that lecture's student PDFs, which are packaged alongside).
 * Built from the same fail-closed publishPlan as the student ZIP — answer
 * keys and handouts are never included.
 */

function xmlEscape(s) {
  return String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function lectureHtml(lecture, files) {
  const links = files.map((f) => `    <li><a href="${xmlEscape(f.zipPath.split('/').pop())}">${xmlEscape(f.label)}</a></li>`).join('\n');
  return `<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>${xmlEscape(lecture.title || lecture.id)}</title></head>
<body>
<h1>${xmlEscape(lecture.id)} — ${xmlEscape(lecture.title || '')}</h1>
<ul>
${links}
</ul>
</body>
</html>
`;
}

export async function collectCommonCartridge(repoRoot, codeRaw) {
  const plan = await publishPlan(repoRoot, codeRaw);
  if (!plan.planned.length) {
    throw new HttpError(409, 'No student files to export yet — build materials in step 3 first (compiled PDFs are exported).');
  }
  // Group planned PDFs by lecture stem (dest: docs/<kind>/<CODE>/<nn>-<slug>[-notes|-assignment|-questions].pdf)
  const byLecture = new Map();
  const kindLabel = (dest) => {
    if (/\/slides\//.test(dest)) return 'Slides';
    if (/\/notes\//.test(dest)) return 'Lecture notes';
    if (/\/assignments\//.test(dest)) return 'Assignment';
    if (/\/competitive-exam\//.test(dest)) return 'Exam practice';
    if (/\/labs\//.test(dest)) return 'Lab sheet';
    if (/\/videos\//.test(dest)) return 'Video';
    return 'File';
  };
  for (const item of plan.planned) {
    const base = item.dest.split('/').pop().replace(/\.pdf$/i, '');
    const m = base.match(/^(\d{1,3}[a-zA-Z]?)[-_]?(.*)$/);
    const lecId = m ? (m[2] ? `${m[1]}-${m[2].replace(/-(notes|assignment|questions|solutions)$/, '')}` : m[1]) : base;
    if (!byLecture.has(lecId)) byLecture.set(lecId, []);
    byLecture.get(lecId).push(item);
  }
  const lectureIds = [...byLecture.keys()].sort();

  const entries = [];
  const resources = [];
  for (const lecId of lectureIds) {
    const items = byLecture.get(lecId);
    const files = [];
    for (const item of items) {
      const abs = resolveWithin(repoRoot, item.src);
      const data = await fs.readFile(abs);
      const st = await fs.stat(abs).catch(() => null);
      const zipPath = `files/${item.dest.replace(/^docs\//, '')}`;
      entries.push({ name: zipPath, data, mtime: st?.mtime });
      files.push({ zipPath, label: kindLabel(item.dest) });
    }
    const htmlName = `files/${lecId}.html`;
    const title = items.length ? lecId : lecId;
    entries.push({
      name: htmlName,
      data: Buffer.from(lectureHtml({ id: lecId, title }, files), 'utf8'),
    });
    resources.push({ lecId, htmlName, files });
  }

  const orgItems = resources.map((r, i) => `        <item identifier="item-${i + 1}" identifierref="res-${i + 1}"><title>${xmlEscape(r.lecId)}</title></item>`).join('\n');
  const resourceXml = resources.map((r, i) => [
    `      <resource identifier="res-${i + 1}" type="webcontent">`,
    `        <file href="${xmlEscape(r.htmlName)}"/>`,
    ...r.files.map((f) => `        <file href="${xmlEscape(f.zipPath)}"/>`),
    '      </resource>',
  ].join('\n')).join('\n');

  const manifest = `<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="acadeng-${xmlEscape(plan.code)}" xmlns="http://www.imsglobal.org/xsd/imscp/root/v1/imscp_v1p1"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://www.imsglobal.org/xsd/imscp/root/v1/imscp_v1p1 imscp_v1p1.xsd http://www.imsglobal.org/xsd/imccc/root/v1p1file/ccv1p1_file.xsd ccv1p1_file.xsd">
  <metadata>
    <schema>IMS Common Cartridge</schema>
    <schemaversion>1.1.0</schemaversion>
  </metadata>
  <organizations>
    <organization identifier="acadeng-${xmlEscape(plan.code)}-org">
      <title>${xmlEscape(plan.code)}</title>
${orgItems}
    </organization>
  </organizations>
  <resources>
${resourceXml}
  </resources>
</manifest>
`;
  const readme = [
    `AcadEng Common Cartridge — ${plan.code}`,
    `Generated ${new Date().toISOString().slice(0, 10)} · ${plan.planned.length} student file(s), ${resources.length} lecture page(s)`,
    '',
    'Import this .zip in Moodle (Course administration → Restore → Import Common Cartridge) or Canvas (Settings → Import Course Content → Common Cartridge).',
    `${plan.privateFiles.length} private file(s) (answer keys, handouts) were excluded and stay on the instructor machine.`,
    '',
  ].join('\n');
  entries.unshift(
    { name: 'imsmanifest.xml', data: Buffer.from(manifest, 'utf8') },
    { name: 'README.txt', data: Buffer.from(readme, 'utf8') },
  );
  return {
    buffer: buildZip(entries),
    filename: `${plan.code}-common-cartridge.zip`,
    files: plan.planned.length,
    lectures: resources.length,
    privateExcluded: plan.privateFiles.length,
  };
}
