import { getLectureSchedule } from './courses.js';
import { HttpError } from './security.js';

/**
 * iCalendar (.ics) export of the lecture schedule. Schedules in this repo
 * are sequences, not dates — so the semester calendar is generated only
 * from explicit instructor-supplied parameters (first date, lecture
 * weekdays Mon=1..Sun=7, start time, duration): lectures are laid onto
 * consecutive matching weekdays from the start date. No date is ever
 * invented. Floating local times (no TZID) import into every calendar.
 */

function isoWeekday(date) {
  return ((date.getUTCDay() + 6) % 7) + 1; // Mon=1 … Sun=7
}

function fmtDate(d) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getUTCFullYear()}${pad(d.getUTCMonth() + 1)}${pad(d.getUTCDate())}`;
}

function foldLine(line) {
  const chunks = [];
  let rest = line;
  while (Buffer.byteLength(rest, 'utf8') > 75) {
    let cut = 73;
    while (cut > 0 && Buffer.byteLength(rest.slice(0, cut), 'utf8') > 73) cut--;
    chunks.push(rest.slice(0, cut));
    rest = ` ${rest.slice(cut)}`;
  }
  chunks.push(rest);
  return chunks.join('\r\n');
}

function escText(s) {
  return String(s || '')
    .replaceAll('\\', '\\\\')
    .replaceAll(';', '\\;')
    .replaceAll(',', '\\,')
    .replaceAll(/\r?\n/g, '\\n');
}

export async function collectScheduleIcs(repoRoot, codeRaw, { start, days, time = '09:00', mins = 60 } = {}) {
  const startStr = String(start || '').trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(startStr)) {
    throw new HttpError(400, 'Query param start=YYYY-MM-DD (first lecture date) is required.');
  }
  const [yy, mm, dd] = startStr.split('-').map(Number);
  const startDate = new Date(Date.UTC(yy, mm - 1, dd));
  if (Number.isNaN(startDate.getTime()) || startDate.toISOString().slice(0, 10) !== startStr) {
    throw new HttpError(400, `Invalid start date "${startStr}".`);
  }
  const daySet = new Set(String(days || '').split(',').map((x) => Number(x.trim())).filter((n) => Number.isInteger(n) && n >= 1 && n <= 7));
  if (!daySet.size) throw new HttpError(400, 'Query param days=1,3,5 (ISO weekdays Mon=1..Sun=7) is required.');
  const timeStr = String(time || '09:00').trim();
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(timeStr)) throw new HttpError(400, 'Query param time=HH:MM (24h) expected.');
  const duration = Number(mins);
  if (!Number.isInteger(duration) || duration < 15 || duration > 480) throw new HttpError(400, 'Query param mins= must be 15–480.');

  const schedule = await getLectureSchedule(repoRoot, codeRaw);
  if (!schedule.exists || !schedule.total) {
    throw new HttpError(409, `No lecture schedule found for ${schedule.code} yet — draft one in Step 2 (Structure) first.`);
  }
  const flat = [];
  for (const unit of schedule.units) {
    for (const l of unit.lectures) flat.push({ ...l, unit: unit.unit });
  }

  const stamp = new Date();
  const stampStr = `${fmtDate(stamp)}T${String(stamp.getUTCHours()).padStart(2, '0')}${String(stamp.getUTCMinutes()).padStart(2, '0')}${String(stamp.getUTCSeconds()).padStart(2, '0')}Z`;
  const hhmm = timeStr.replace(':', '');
  const events = [];
  let cursor = new Date(startDate);
  for (const l of flat) {
    while (!daySet.has(isoWeekday(cursor))) cursor = new Date(cursor.getTime() + 86400000);
    const dateStr = fmtDate(cursor);
    const desc = [
      l.unit ? `Unit: ${l.unit}` : '',
      l.subtopics ? `Subtopics: ${l.subtopics}` : '',
      l.readings && l.readings !== '—' ? `Readings: ${l.readings}` : '',
      l.deliverable && l.deliverable !== '—' ? `Deliverable: ${l.deliverable.replace(/\*\*/g, '')}` : '',
      l.builtLectureId ? `Materials built (${l.builtLectureId})` : 'Materials not built yet',
    ].filter(Boolean).join('\n');
    events.push([
      'BEGIN:VEVENT',
      `UID:acadeng-${schedule.code}-lecture-${l.number}@acadeng.netlify.app`,
      `DTSTAMP:${stampStr}`,
      `DTSTART:${dateStr}T${hhmm}00`,
      `DURATION:PT${duration}M`,
      `SUMMARY:${escText(`${schedule.code} L${l.number}: ${l.title}`)}`,
      `DESCRIPTION:${escText(desc)}`,
      'END:VEVENT',
    ].join('\r\n'));
    cursor = new Date(cursor.getTime() + 86400000);
  }
  const ics = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//AcadEng//Lecture Schedule//EN',
    `X-WR-CALNAME:${escText(`${schedule.code} lecture schedule`)}`,
    ...events,
    'END:VCALENDAR',
    '',
  ].join('\r\n');
  const folded = ics.split('\r\n').map(foldLine).join('\r\n');
  return {
    buffer: Buffer.from(folded, 'utf8'),
    filename: `${schedule.code}-schedule.ics`,
    events: flat.length,
  };
}
