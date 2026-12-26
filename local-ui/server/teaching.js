export const narrationLanguages = Object.freeze({
  en: 'English',
  hi: 'Hindi',
  'hi-en': 'Hindi + English',
  ur: 'Urdu',
});

export function videoLanguage(options) {
  const code = options?.narration;
  return typeof code === 'string' && Object.hasOwn(narrationLanguages, code) ? code : '';
}

const guidance = new Map([
  [
    'Foundation',
    'Define unfamiliar terms. Model each step with small values, then ask for one similar step.',
  ],
  ['Applied', 'Solve a realistic case with units and assumptions. Fade hints in a second case.'],
  ['Advanced', 'Derive the result, test a boundary case and require justification of a trade-off.'],
  [
    'Exam challenge',
    'Include a timed multi-step transfer question with plausible distractors and a marking rationale in instructor material only.',
  ],
]);

export function teachingGuidance(raw, video = false) {
  if (!raw) return '';
  let data;
  try {
    data = JSON.parse(raw);
  } catch {
    /* earlier briefs were plain text */
  }
  if (!data || typeof data !== 'object') return String(raw).trim().slice(0, 1200);
  const fields = video
    ? ['level', 'rigor', 'goal', 'context', 'support']
    : ['level', 'rigor', 'language', 'minutes', 'goal', 'context', 'support', 'length'];
  const lines = fields
    .filter((k) => typeof data[k] === 'string' && data[k].trim())
    .map((k) => k + ' = ' + data[k].trim().slice(0, 180));
  if (guidance.has(data.rigor)) lines.push(guidance.get(data.rigor));
  if (!video)
    lines.push(
      'Use the written language for learner prose. Keep code identifiers, equations and citations intact. Minutes refer to class time. Adapt depth to the requested length without removing required sections.',
    );
  return lines.join('\n');
}

export const slideLanguage = `
Write slides in plain language at every difficulty level, in the instructor's chosen written language. Increase difficulty through the problem and reasoning. Keep the wording easy to follow.
Give each teaching slide one main idea. Use short sentences and familiar verbs. Start a new concept with the smallest concrete example, then name the concept. Define necessary technical terms and symbols in everyday words when first used.
For a calculation or process, show what changes at each step and why. Explain what the result means. Keep definitions exact, including assumptions, units and edge cases.
Before delivery, read the slide as a student seeing the idea for the first time. Replace jargon, spell out unfamiliar abbreviations and fill in missing links in the reasoning. Split crowded explanations across slides when the task allows. Preserve the requested level of challenge.`;
