import fs from 'node:fs/promises';
import path from 'node:path';
import { publishPlan } from './courses.js';
import { HttpError, resolveWithin } from './security.js';

/**
 * Student pack ZIP: every student-safe PDF from the publish plan in one
 * downloadable archive (for hand-upload to Moodle/Classroom/Canvas).
 * Answer keys, handouts and other private files are never included —
 * publishPlan's fail-closed classification is the single source of truth.
 * Stored (no compression) ZIP written by hand: PDFs/mp4 are already
 * compressed, and this avoids a new dependency in the daemon bundle.
 */

const CRC_TABLE = (() => {
  const table = new Int32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c;
  }
  return table;
})();

export function crc32(buf) {
  let crc = 0xffffffff;
  for (let i = 0; i < buf.length; i++) crc = CRC_TABLE[(crc ^ buf[i]) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

function dosDateTime(date) {
  const year = Math.max(1980, date.getFullYear());
  const dosDate = ((year - 1980) << 9) | ((date.getMonth() + 1) << 5) | date.getDate();
  const dosTime = (date.getHours() << 11) | (date.getMinutes() << 5) | Math.floor(date.getSeconds() / 2);
  return { dosDate, dosTime };
}

/** entries: [{ name (posix zip path), data (Buffer), mtime (Date, optional) }] */
export function buildZip(entries) {
  const chunks = [];
  const central = [];
  let offset = 0;
  for (const e of entries) {
    const nameBuf = Buffer.from(e.name, 'utf8');
    const crc = crc32(e.data);
    const { dosDate, dosTime } = dosDateTime(e.mtime || new Date());
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4); // version needed
    local.writeUInt16LE(0x0800, 6); // UTF-8 filename flag
    local.writeUInt16LE(0, 8); // store
    local.writeUInt16LE(dosTime, 10);
    local.writeUInt16LE(dosDate, 12);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(e.data.length, 18);
    local.writeUInt32LE(e.data.length, 22);
    local.writeUInt16LE(nameBuf.length, 26);
    chunks.push(local, nameBuf, e.data);

    const cen = Buffer.alloc(46);
    cen.writeUInt32LE(0x02014b50, 0);
    cen.writeUInt16LE(20, 4); // version made by
    cen.writeUInt16LE(20, 6); // version needed
    cen.writeUInt16LE(0x0800, 8);
    cen.writeUInt16LE(0, 10);
    cen.writeUInt16LE(dosTime, 12);
    cen.writeUInt16LE(dosDate, 14);
    cen.writeUInt32LE(crc, 16);
    cen.writeUInt32LE(e.data.length, 20);
    cen.writeUInt32LE(e.data.length, 24);
    cen.writeUInt16LE(nameBuf.length, 28);
    cen.writeUInt32LE(offset, 42);
    central.push(cen, nameBuf);
    offset += 30 + nameBuf.length + e.data.length;
  }
  const centralBuf = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralBuf.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...chunks, centralBuf, end]);
}

export async function collectStudentZip(repoRoot, codeRaw, { lecture } = {}) {
  const plan = await publishPlan(repoRoot, codeRaw, { lecture });
  if (!plan.planned.length) {
    throw new HttpError(409, 'No student files to pack yet — build materials in step 3 first (compiled PDFs are packed).');
  }
  const entries = [];
  const lines = [
    `AcadEng student pack — ${plan.code}`,
    `Generated ${new Date().toISOString().slice(0, 10)} · ${plan.planned.length} student file(s)`,
    '',
    ...plan.planned.map((p) => p.dest.replace(/^docs\//, '')),
    '',
    `${plan.privateFiles.length} private file(s) (answer keys, handouts) were excluded and stay on the instructor machine.`,
    '',
  ];
  entries.push({ name: 'README.txt', data: Buffer.from(lines.join('\n'), 'utf8') });
  for (const item of plan.planned) {
    const abs = resolveWithin(repoRoot, item.src);
    const data = await fs.readFile(abs);
    const st = await fs.stat(abs).catch(() => null);
    entries.push({ name: item.dest.replace(/^docs\//, ''), data, mtime: st?.mtime });
  }
  return {
    buffer: buildZip(entries),
    filename: plan.lecture ? `${plan.code}-${plan.lecture.id}-pack.zip` : `${plan.code}-student-pack.zip`,
    files: entries.length - 1,
    privateExcluded: plan.privateFiles.length,
  };
}
