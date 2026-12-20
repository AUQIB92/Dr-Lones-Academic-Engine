import path from 'node:path';
import { publishPlan } from './courses.js';
import { HttpError, resolveWithin } from './security.js';
import { buildZip } from './student-zip.js';
import { parseAnswers, parseQuestion, splitItems } from './moodle-quiz.js';
import fs from 'node:fs/promises';

/**
 * QTI 2.1 quiz package export (Canvas "Import Course Content → QTI",
 * Moodle QTI import): a zip with imsmanifest.xml + one assessmentItem XML
 * per question, parsed from the same CompetitiveExam tex the Moodle XML
 * exporter reads. MCQ/MSQ → choiceInteraction (1 / max choices), NAT →
 * textEntryInteraction short answer. Unparseable items are skipped and
 * counted, never guessed.
 */

function esc(s) {
  return String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}
const para = (t) => `<p>${esc(t)}</p>`;

async function readIf(repoRoot, rel) {
  try {
    return await fs.readFile(resolveWithin(repoRoot, rel), 'utf8');
  } catch {
    return null;
  }
}

function mcqItem(id, title, q, ans) {
  const correct = new Set(ans.letters);
  const maxChoices = correct.size === 1 ? '1' : '0';
  const choices = q.options.map((o) => `        <simpleChoice identifier="${o.letter}">${esc(o.text)}</simpleChoice>`).join('\n');
  const correctVals = [...correct].map((l) => `          <qti:value>${l}</qti:value>`).join('\n');
  const feedback = ans.feedback
    ? `\n    <qti:modalFeedback outcomeIdentifier="FEEDBACK" showHide="show">${para(ans.feedback)}</qti:modalFeedback>`
    : '';
  return `<?xml version="1.0" encoding="UTF-8"?>
<assessmentItem xmlns="http://www.imsglobal.org/xsd/imsqti_v2p1" xmlns:qti="http://www.imsglobal.org/xsd/imsqti_v2p1" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.imsglobal.org/xsd/imsqti_v2p1 imsqti_v2p1.xsd" identifier="${id}" title="${esc(title)}" adaptive="false" timeDependent="false">
  <responseDeclaration identifier="RESPONSE" cardinality="${correct.size > 1 ? 'multiple' : 'single'}" baseType="identifier">
    <correctResponse>
${correctVals}
    </correctResponse>
  </responseDeclaration>
  <outcomeDeclaration identifier="SCORE" cardinality="single" baseType="float"><defaultValue><qti:value>0</qti:value></defaultValue></outcomeDeclaration>
  <itemBody>
    <choiceInteraction responseIdentifier="RESPONSE" shuffle="true" maxChoices="${maxChoices}">
      <qti:prompt>${para(q.stem)}</qti:prompt>
${choices}
    </choiceInteraction>${feedback}
  </itemBody>
  <responseProcessing template="match_correct"/>
</assessmentItem>
`;
}

function natItem(id, title, q, ans) {
  return `<?xml version="1.0" encoding="UTF-8"?>
<assessmentItem xmlns="http://www.imsglobal.org/xsd/imsqti_v2p1" xmlns:qti="http://www.imsglobal.org/xsd/imsqti_v2p1" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.imsglobal.org/xsd/imsqti_v2p1 imsqti_v2p1.xsd" identifier="${id}" title="${esc(title)}" adaptive="false" timeDependent="false">
  <responseDeclaration identifier="RESPONSE" cardinality="single" baseType="string">
    <correctResponse><qti:value>${esc(ans.value)}</qti:value></correctResponse>
  </responseDeclaration>
  <outcomeDeclaration identifier="SCORE" cardinality="single" baseType="float"><defaultValue><qti:value>0</qti:value></defaultValue></outcomeDeclaration>
  <itemBody>${para(q.stem)}<textEntryInteraction responseIdentifier="RESPONSE" expectedLength="12"/>${ans.feedback ? `<qti:modalFeedback outcomeIdentifier="FEEDBACK" showHide="show">${para(ans.feedback)}</qti:modalFeedback>` : ''}
  </itemBody>
  <responseProcessing template="match_correct"/>
</assessmentItem>
`;
}

export async function collectQtiPackage(repoRoot, codeRaw, { lecture } = {}) {
  const plan = await publishPlan(repoRoot, codeRaw, { lecture });
  const examSrcs = [...new Set(plan.planned.filter((p) => /competitive-exam/.test(p.dest)).map((p) => p.src))];
  if (!examSrcs.length) {
    throw new HttpError(409, 'No exam-practice sets to export yet — build CompetitiveExam materials in step 3 first.');
  }
  const entries = [];
  const itemRefs = [];
  let exported = 0;
  let skipped = 0;
  let seq = 0;
  for (const qPdfRel of examSrcs) {
    const qSrcRel = qPdfRel.replace(/\.pdf$/i, '.tex');
    const aSrcRel = qSrcRel.replace(/-questions\.tex$/i, '-answers.tex');
    const [qTex, aTex] = await Promise.all([readIf(repoRoot, qSrcRel), readIf(repoRoot, aSrcRel)]);
    if (!qTex || !aTex) { skipped += 1; continue; }
    const answers = parseAnswers(aTex);
    const cat = path.basename(qSrcRel, '.tex').replace(/-questions$/, '');
    for (const item of splitItems(qTex)) {
      const q = parseQuestion(item.body);
      const ans = answers.get(item.n);
      if (!ans || !q.stem) { skipped += 1; continue; }
      seq += 1;
      const id = `q${seq}`;
      const title = `${cat} Q${item.n}`;
      if (q.type === 'NAT') {
        if (!ans.value) { skipped += 1; seq -= 1; continue; }
        entries.push({ name: `items/${id}.xml`, data: Buffer.from(natItem(id, title, q, ans), 'utf8') });
      } else {
        if (!q.options.length || !ans.letters.length) { skipped += 1; seq -= 1; continue; }
        entries.push({ name: `items/${id}.xml`, data: Buffer.from(mcqItem(id, title, q, ans), 'utf8') });
      }
      itemRefs.push({ id, title: `${cat} — Q${item.n}` });
      exported += 1;
    }
  }
  if (!exported) {
    throw new HttpError(409, `Found ${examSrcs.length} exam set(s) but no parseable questions with matching answer keys — nothing exported.`);
  }
  const manifestItems = itemRefs.map((r) => `        <item identifier="${r.id}-ref" identifierref="${r.id}"><title>${esc(r.title)}</title></item>`).join('\n');
  const resources = itemRefs.map((r) => `      <resource identifier="${r.id}" type="imsqti_xmlv2p1"><file href="items/${r.id}.xml"/></resource>`).join('\n');
  const manifest = `<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="acadeng-${esc(plan.code)}-qti" xmlns="http://www.imsglobal.org/xsd/imscp/root/v1/imscp_v1p1">
  <metadata><schema>IMS QTI</schema><schemaversion>2.1.0</schemaversion></metadata>
  <organizations>
    <organization identifier="acadeng-${esc(plan.code)}-qti-org">
      <title>${esc(plan.code)} exam practice</title>
${manifestItems}
    </organization>
  </organizations>
  <resources>
${resources}
  </resources>
</manifest>
`;
  entries.unshift({ name: 'imsmanifest.xml', data: Buffer.from(manifest, 'utf8') });
  return {
    buffer: buildZip(entries),
    filename: `${plan.code}-qti-quiz.zip`,
    questions: exported,
    skipped,
  };
}
