import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { findOnPath } from './runners/base.js';
import { lectureArtifacts } from './courses.js';
import { blocks } from './revisions.js';
import { extractCitationsFromText } from './citations.js';
import { texToText } from './moodle-quiz.js';
import { HttpError } from './security.js';

export const runTool = async (name, args, options = {}) => {
  const exe = findOnPath(name);
  if (!exe)
    throw new HttpError(409, 'Install ' + name + ' and restart Studio. PDF tools are part of Poppler.');
  return promisify(execFile)(exe, args, { windowsHide: true, timeout: 30000, maxBuffer: 8e6, ...options });
};
export const hash = (s) => crypto.createHash('sha256').update(s).digest('hex');
export function local(root, rel) {
  let p = path.resolve(root);
  for (const part of rel.split('/')) {
    if (!part || part === '.' || part === '..' || /[\\:\0]/.test(part))
      throw new HttpError(400, 'Invalid path.');
    p = path.join(p, part);
    if (fs.lstatSync(p, { throwIfNoEntry: false })?.isSymbolicLink())
      throw new HttpError(400, 'Choose a regular workspace file.');
  }
  return p;
}
export function save(file, data) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = file + '.' + crypto.randomUUID();
  fs.writeFileSync(tmp, JSON.stringify(data), { flag: 'wx', mode: 0o600 });
  fs.renameSync(tmp, file);
}
function read(file) {
  return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {};
}
export async function lectureFiles(root, code, lecture) {
  if (
    typeof code !== 'string' ||
    typeof lecture !== 'string' ||
    !/^[\w-]+$/.test(code) ||
    !/^[\w-]+$/.test(lecture)
  )
    throw new HttpError(400, 'Choose a course and lecture.');
  const { lectures } = await lectureArtifacts(root, code);
  return lectures.find((l) => l.id === lecture)?.artifacts || {};
}
function stamp(root, file) {
  const p = local(root, file),
    s = fs.statSync(p, { throwIfNoEntry: false });
  if (!s?.isFile()) return '';
  return s.size > 4e6 ? s.size + '-' + s.mtimeMs : hash(fs.readFileSync(p));
}
export async function snapshot(root, code, lecture) {
  const artifacts = await lectureFiles(root, code, lecture);
  const inputs = ['syllabi/' + code + '-plans/' + lecture + '.md', ...(artifacts.slides || [])];
  const result = {};
  for (const [kind, files] of Object.entries(artifacts)) {
    for (const file of files) {
      const deps =
        kind === 'slides'
          ? inputs.slice(0, 1)
          : kind === 'notes'
            ? inputs
            : [...inputs, ...(artifacts.notes || [])];
      if (file.endsWith('.mp4')) deps.push(...files.filter((f) => f.endsWith('.md')));
      result[file] = {
        kind,
        version: stamp(root, file),
        deps: Object.fromEntries(deps.map((f) => [f, stamp(root, f)])),
      };
    }
  }
  return result;
}
const manifest = (root, code, lecture) => local(root, '.studio/review/' + code + '/' + lecture + '.json');
export async function recordBuilt(root, code, lecture, before) {
  const now = await snapshot(root, code, lecture);
  const file = manifest(root, code, lecture),
    saved = read(file);
  for (const [name, value] of Object.entries(now)) {
    if (value.version !== before[name]?.version) saved[name] = value;
  }
  save(file, saved);
}
export function clarity(tex, known = []) {
  const seen = new Set(known),
    issues = [];
  const frames = blocks(tex);
  frames.forEach((m, index) => {
    const raw = m[0].replace(/(^|[^\\])%.*$/gm, '$1');
    const text = texToText(raw);
    const add = (problem, fix) => issues.push({ index, problem, fix, excerpt: text.slice(0, 180) });
    if (text.split(/\s+/).length > 85) add('Dense slide', 'Shorten the wording and focus on one key idea.');
    if (text.split(/[.!?।]/).some((s) => s.trim().split(/\s+/).length > 32))
      add('Long sentence', 'Break the long sentence into small steps.');
    for (const word of new Set(text.match(/\b[A-Z]{2,7}\b/g) || [])) {
      if (!seen.has(word) && !text.includes('(' + word + ')') && !text.includes(word + ' ('))
        add('First use of ' + word, 'Explain ' + word + ' in everyday words before using it.');
      seen.add(word);
    }
    if (
      /\\begin\{definition\}|\bdefined as\b/i.test(raw) &&
      !frames.slice(index, index + 3).some((f) => /example|e\.g\.|suppose|उदाहरण/i.test(f[0]))
    )
      add('Definition without a nearby example', 'Add a tiny concrete example with the same terminology.');
    if (
      /(?:\\Rightarrow|\\implies|=>).*?(?:\\Rightarrow|\\implies|=>)/s.test(raw) &&
      !/\b(because|since|therefore)\b/i.test(text)
    )
      add('Check the reasoning', 'Explain why the intermediate step follows.');
  });
  return { count: frames.length, issues };
}
export async function review(root, b) {
  const { code, lecture } = b;
  const now = await snapshot(root, code, lecture);
  const file = manifest(root, code, lecture),
    saved = read(file);
  const stateFile = local(root, '.studio/review/' + code + '/' + lecture + '.decisions.json');
  const state = read(stateFile);
  const outputs = Object.entries(now).map(([name, v]) => {
    const prior = saved[name];
    const changed = prior
      ? [...new Set([...Object.keys(prior.deps), ...Object.keys(v.deps)])].filter(
          (f) => prior.deps[f] !== v.deps[f],
        )
      : [];
    return {
      name,
      kind: v.kind,
      changed,
      status: !prior
        ? 'Unknown'
        : changed.length
          ? 'Review needed'
          : prior.version !== v.version
            ? 'Edited'
            : 'Current',
      edited: !!prior && prior.version !== v.version,
    };
  });
  if (b.accept) {
    if (!Object.hasOwn(now, b.accept) || hash(JSON.stringify(now)) !== b.version)
      throw new HttpError(409, 'Files changed. Refresh the review.');
    saved[b.accept] = now[b.accept];
    save(file, saved);
  }
  const base = 'master_supporting_docs/' + code + '/supporting_books';
  const dir = local(root, base);
  const books = fs.existsSync(dir)
    ? fs
        .readdirSync(dir, { withFileTypes: true })
        .filter((x) => x.isDirectory())
        .map((x) => x.name)
        .filter((x) => fs.existsSync(local(root, base + '/' + x + '/book.pdf')))
    : [];
  const decks = [],
    claims = [];
  for (const [name, v] of Object.entries(now)) {
    if (!['slides', 'notes'].includes(v.kind)) continue;
    const tex = fs.readFileSync(local(root, name), 'utf8');
    if (v.kind === 'slides') decks.push({ name, ...clarity(tex, b.known || []) });
    const lines = tex.split('\n');
    const refs = extractCitationsFromText(tex, name, true).filter(
      (ref, _, all) =>
        ref.kind === 'book-page' ||
        !all.some(
          (parent) =>
            parent.kind === 'book-page' &&
            parent.line === ref.line &&
            parent.column <= ref.column &&
            parent.column + parent.citation.length > ref.column,
        ),
    );
    for (const ref of refs) {
      const id = hash(JSON.stringify([name, v.version, ref.line, ref.citation, ref.column]));
      const prior = state[id];
      let decision = 'Unresolved';
      const book = prior?.book;
      if (book && books.includes(book) && stamp(root, base + '/' + book + '/book.pdf') === prior.version)
        decision = prior.decision;
      claims.push({
        ...ref,
        id,
        text: lines
          .slice(Math.max(0, ref.line - 2), ref.line)
          .join('\n')
          .slice(-700),
        decision,
        book,
        page: prior?.page || Number(ref.citation.match(/(?:pp?\.|pages?)\s*(\d+)/i)?.[1] || 1),
      });
    }
  }
  if (b.claim) {
    const claim = claims.find((c) => c.id === b.claim);
    if (!claim || !books.includes(b.book) || !Number.isInteger(b.page) || b.page < 1 || b.page > 99999)
      throw new HttpError(400, 'Choose a current reference, book and PDF page.');
    const rel = base + '/' + b.book + '/book.pdf',
      version = stamp(root, rel);
    const token = hash(JSON.stringify([b.claim, b.book, b.page, version]));
    if (b.decision) {
      if (b.token !== token || !['Supported', 'Disputed', 'Unresolved'].includes(b.decision))
        throw new HttpError(409, 'Reopen this source page before recording a decision.');
      state[claim.id] = { book: b.book, page: b.page, version, decision: b.decision };
      save(stateFile, state);
    } else {
      const p = String(b.page);
      if (!findOnPath('pdftotext'))
        return {
          token,
          excerpt: 'Open the PDF below to check this page. Install Poppler for text extraction.',
          rel,
        };
      const { stdout } = await runTool('pdftotext', ['-f', p, '-l', p, local(root, rel), '-']);
      return { token, excerpt: stdout.trim().slice(0, 4000), rel };
    }
  }
  return { outputs, version: hash(JSON.stringify(now)), decks, claims, books };
}
