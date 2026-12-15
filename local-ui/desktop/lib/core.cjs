'use strict';
/**
 * Pure helpers for the desktop shell — no Electron imports, so they are
 * unit-testable with `node --test` (see tests/desktop.test.js).
 */
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');

const PREFERRED_UI_PORT = 4310;
const PREFERRED_DAEMON_PORT = 4311;

/** Is `port` free on loopback right now? */
function isPortFree(port, host = '127.0.0.1') {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.once('error', () => resolve(false));
    srv.listen(port, host, () => srv.close(() => resolve(true)));
  });
}

/**
 * Pick the preferred port, falling back to an OS-assigned free port.
 * Returns { port, preferred } — preferred=false means we had to move.
 */
async function pickPort(preferred) {
  if (preferred && (await isPortFree(preferred))) return { port: preferred, preferred: true };
  const port = await new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const p = srv.address().port;
      srv.close(() => resolve(p));
    });
  });
  return { port, preferred: false };
}

/** A folder looks like an Acadexa workspace when it has the spine. */
function looksLikeWorkspace(dir) {
  if (!dir) return false;
  try {
    const has = (p) => fs.existsSync(path.join(dir, p));
    return has('syllabi') || has('Slides') || has('master_supporting_docs');
  } catch {
    return false;
  }
}

const SCAFFOLD_DIRS = [
  'Courses',
  'syllabi',
  'Slides',
  'Notes',
  'Assignments',
  'Labs',
  'CompetitiveExam',
  'Videos',
  'InstructorHandouts',
  'master_supporting_docs',
  'Preambles',
  'docs',
];

/** Marker line in the scaffolded fallback preamble (real repo header replaces it). */
const SCAFFOLD_PREAMBLE_MARKER = 'auto-created for new workspaces';

/** True when header.tex is missing or still the generic scaffold placeholder. */
function isScaffoldPreamble(text) {
  const t = String(text || '');
  return !t.trim() || t.includes(SCAFFOLD_PREAMBLE_MARKER);
}

const MINIMAL_HEADER = `% Acadexa — shared Beamer preamble (auto-created for new workspaces)
\\usepackage{iftex}
\\ifPDFTeX \\usepackage[utf8]{inputenc} \\fi
\\usepackage{amsmath, amssymb, amsthm, booktabs, graphicx}
\\usepackage{xcolor}
\\definecolor{primary-blue}{HTML}{012169}
\\definecolor{primary-gold}{HTML}{B9975B}
\\usepackage[colorlinks=true, linkcolor=primary-blue, urlcolor=primary-blue]{hyperref}
\\usetheme{Madrid}
\\setbeamercolor{structure}{fg=primary-blue}
\\setbeamertemplate{navigation symbols}{}
\\newcommand{\\coursecode}[1]{\\def\\@coursecode{#1}}
\\newcommand{\\key}[1]{{\\color{primary-gold}\\textbf{#1}}}
\\newcommand{\\good}[1]{{\\color{green!50!black}#1}}
\\newcommand{\\bad}[1]{{\\color{red!70!black}#1}}
\\newcommand{\\muted}[1]{{\\color{gray}#1}}
`;

const WORKSPACE_README = `# My Acadexa workspace

Created by Acadexa — The Intelligence Behind Great Teaching. Open this folder in the
app any time — your syllabus, slides, notes, assignments and sources live here,
entirely on this machine.

## Course-wise view (start here)
\`Courses/<CODE>/\` — one folder per course with links to everything for it:
\`syllabus.md\`, \`slides/\`, \`notes/\`, \`assignments/\`, \`labs/\`,
\`exam-practice/\`, \`videos/\`, \`instructor/\`, \`sources/\`, \`published/\`.
These are links to the canonical folders below (single source of truth).

## Canonical folders (used by the repo skills)
- \`syllabi/<CODE>.md\` — one syllabus per course
- \`Slides/<CODE>/\`, \`Notes/<CODE>/\`, \`Assignments/<CODE>/\` — lecture materials (.tex + .pdf)
- \`Labs/<CODE>/\`, \`CompetitiveExam/<CODE>/\`, \`Videos/<CODE>/\`, \`InstructorHandouts/<CODE>/\`
- \`master_supporting_docs/<CODE>/\` — your textbooks & papers (never uploaded)
- \`docs/\` — published course hub site (GitHub Pages source: main → /docs)
- \`Preambles/header.tex\` — shared LaTeX preamble (edit freely)
`;

/**
 * Create the workspace spine in `dir` if missing. Never overwrites user files.
 * Returns the list of paths created (relative, for logging/UI).
 */
function scaffoldWorkspace(dir) {
  const created = [];
  fs.mkdirSync(dir, { recursive: true });
  for (const d of SCAFFOLD_DIRS) {
    const abs = path.join(dir, d);
    if (!fs.existsSync(abs)) { fs.mkdirSync(abs, { recursive: true }); created.push(d + '/'); }
  }
  const writeIfMissing = (rel, content) => {
    const abs = path.join(dir, rel);
    if (!fs.existsSync(abs)) { fs.writeFileSync(abs, content, 'utf8'); created.push(rel); }
  };
  writeIfMissing(path.join('Preambles', 'header.tex'), MINIMAL_HEADER);
  writeIfMissing('Bibliography_base.bib', '% Shared bibliography — add entries as `@article{key, ...}`.\n');
  writeIfMissing('README.md', WORKSPACE_README);
  return created;
}

/** Tiny JSON settings store (workspace path, window bounds, last course). */
function readSettings(file) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch { return {}; }
}
function writeSettings(file, settings) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(settings, null, 2), 'utf8');
  fs.renameSync(tmp, file);
}

module.exports = {
  PREFERRED_UI_PORT,
  PREFERRED_DAEMON_PORT,
  isPortFree,
  pickPort,
  looksLikeWorkspace,
  scaffoldWorkspace,
  SCAFFOLD_DIRS,
  SCAFFOLD_PREAMBLE_MARKER,
  isScaffoldPreamble,
  readSettings,
  writeSettings,
};
