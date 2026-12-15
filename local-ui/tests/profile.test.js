import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { parseCvText, saveCv, getProfile, saveInstructorDetails, getInstructorDetailsSync } from '../server/profile.js';
import { buildPrompt } from '../server/runners/prompts.js';
import { generateCourseHub } from '../server/hub.js';

const LINE_CV = `Jane Doe
Associate Professor of Computer Science
Example University
jane@example.edu | https://github.com/janedoe

## About
Jane teaches algorithms and distributed systems to undergraduate students.

## Research Interests
Algorithms, Distributed Systems

## Experience
Associate Professor
Example University
Mar 2022 – Present
• Teaches algorithms and data structures

Assistant Professor
Other College
Aug 2018 – Feb 2022
• Taught introductory programming

## Education
PhD in Computer Science
Example University
2014 - 2018

## Publications
2023 A Fast Algorithm for Graphs, (Journal of Examples)
2021 Systems at Scale, (Conference on Systems)

## Honors & Awards
2020 Best Paper Award
2019 Teaching Excellence Award
`;

const FLAT_CV = `Dr. Jane Doe
DATA SCIENTIST · MACHINE LEARNING RESEARCHER
Example InstituteCity, State, India
jane@example.edu

Education
Example InstituteCity, State, India
PHD. IN COMPUTER SCIENCE2017 - 2021
•Explored learning systems.

Experience
Example LabsCity, India
SENIOR RESEARCHERMarch 2022 – Present
•Worked on machine learning systems.
`;

async function fixture() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-profile-'));
  const files = [
    'syllabi/CSX.md',
    'syllabi/CSX-lecture-schedule.md',
    'Slides/CSX/01-intro.tex', 'Slides/CSX/01-intro.pdf',
    'Notes/CSX/01-intro-notes.tex', 'Notes/CSX/01-intro-notes.pdf',
    'Assignments/CSX/01-intro-assignment.tex', 'Assignments/CSX/01-intro-assignment.pdf',
    'Assignments/CSX/01-intro-solutions.tex', 'Assignments/CSX/01-intro-solutions.pdf',
  ];
  for (const rel of files) {
    const abs = path.join(root, rel);
    await fs.mkdir(path.dirname(abs), { recursive: true });
    if (rel.endsWith('.md')) {
      await fs.writeFile(abs, rel.endsWith('lecture-schedule.md')
        ? '# CSX — Lecture Schedule\n\n## Unit 1 (1 lecture)\n| # | Lecture title | Key subtopics | Readings | Deliverable |\n|---|---|---|---|---|\n| 1 | Welcome to the subject | Intro concepts | Book Ch. 1 | — |\n'
        : '# Test Course (CSX)\n\n## Course description\nAn introductory course on testing things.\n\n## Weekly schedule\n\n| Week | Topic |\n|---|---|\n| 1 | Welcome to the subject |\n', 'utf8');
    } else {
      await fs.writeFile(abs, rel.endsWith('.tex') ? '% tex\n' : '%PDF-fake', 'utf8');
    }
  }
  return root;
}

test('parseCvText extracts a line-oriented CV into the homepage profile', () => {
  const p = parseCvText(LINE_CV, 'jane-doe-cv.md');
  assert.equal(p.name, 'Jane Doe');
  assert.equal(p.role, 'Associate Professor');
  assert.equal(p.affiliation, 'Example University');
  assert.equal(p.email, 'jane@example.edu');
  assert.ok(p.links.some((l) => l.label === 'GitHub' && l.href.includes('github.com/janedoe')));
  assert.deepEqual(p.interests, ['Algorithms', 'Distributed Systems']);
  assert.equal(p.experience.length, 2);
  assert.equal(p.experience[0].role, 'Associate Professor');
  assert.equal(p.experience[0].org, 'Example University');
  assert.match(p.experience[0].period, /2022/);
  assert.equal(p.education.length, 1);
  assert.match(p.education[0].degree, /PhD in Computer Science/);
  assert.equal(p.education[0].institution, 'Example University');
  assert.equal(p.publications.length, 2);
  assert.equal(p.publications[0].year, '2023');
  assert.equal(p.publications[0].title, 'A Fast Algorithm for Graphs');
  assert.equal(p.publications[0].venue, 'Journal of Examples');
  assert.equal(p.awards.length, 2);
  assert.match(p.about, /Jane teaches algorithms/);
});

test('parseCvText handles flattened PDF text (joined title/dates, org/location)', () => {
  const p = parseCvText(FLAT_CV, 'jane-doe-cv.pdf');
  assert.equal(p.name, 'Dr. Jane Doe');
  assert.equal(p.headline, 'Data Scientist · Machine Learning Researcher');
  assert.equal(p.role, 'Senior Researcher');
  assert.equal(p.affiliation, 'Example Labs');
  assert.equal(p.location, 'City, India');
  assert.equal(p.education[0].institution, 'Example Institute');
  assert.equal(p.education[0].location, 'City, State, India');
  assert.match(p.education[0].degree, /PhD\.? in Computer Science/i);
  assert.match(p.experience[0].text, /machine learning systems/);
  assert.deepEqual(p.interests, ['Data Scientist', 'Machine Learning']);
});

test('CV upload drives docs/index.html homepage and keeps custom homepages untouched', async () => {
  const root = await fixture();
  try {
    const cvBytes = Buffer.from(LINE_CV, 'utf8');
    const saved = await saveCv(root, {
      filename: 'Jane-Doe-CV.md', mime: 'text/markdown',
      dataBase64: cvBytes.toString('base64'), text: LINE_CV,
    });
    assert.equal(saved.ok, true);
    assert.equal(saved.homepage.homepageWritten, true);
    assert.equal(saved.cv.url, 'CV/Jane-Doe-CV.md');
    await fs.access(path.join(root, 'docs', 'CV', 'Jane-Doe-CV.md'));
    const prof = await getProfile(root);
    assert.equal(prof.hasProfile, true);
    assert.equal(prof.profile.name, 'Jane Doe');

    const out = await generateCourseHub(root);
    assert.equal(out.ok, true);
    assert.equal(out.homepageWritten, true);
    assert.equal(out.homepageSource, 'cv');
    assert.equal(out.landingWritten, false);

    const home = await fs.readFile(path.join(root, 'docs', 'index.html'), 'utf8');
    assert.match(home, /^<!-- ae-homepage -->/);
    assert.match(home, /Jane Doe/);
    assert.match(home, /class="hero hero-photo hero-photo--home"/);
    assert.match(home, /class="strip"/);
    assert.match(home, /id="experience"/);
    assert.match(home, /id="education"/);
    assert.match(home, /id="research"/);
    assert.match(home, /id="courses"/);
    assert.match(home, /class="tile"/);
    assert.match(home, /href="courses\/csx\/"/);
    assert.match(home, /href="CV\/Jane-Doe-CV\.md"/);
    assert.match(home, /assets\/courseware\.css/);
    assert.doesNotMatch(home, /solutions/);

    const page = await fs.readFile(path.join(root, 'docs/courses/csx/index.html'), 'utf8');
    assert.match(page, /Course syllabus/);
    assert.match(page, /Unit 01/);
    assert.match(page, /href="#syllabus"/);
    assert.match(page, /href="#lectures"/);
    assert.match(page, /\.\.\/\.\.\/slides\/CSX\/01-intro\.pdf/);
    assert.match(page, /\.\.\/\.\.\/notes\/CSX\/01-intro-notes\.pdf/);
    assert.match(page, /\.\.\/\.\.\/assignments\/CSX\/01-intro-assignment\.pdf/);
    assert.doesNotMatch(page, /solutions/);
    assert.match(page, /Open course materials from Jane Doe/);

    // A custom pre-existing homepage is never overwritten by a CV upload.
    const root2 = await fixture();
    try {
      await fs.mkdir(path.join(root2, 'docs'), { recursive: true });
      await fs.writeFile(path.join(root2, 'docs', 'index.html'), '<!doctype html><h1>My custom site</h1>');
      const res = await saveCv(root2, { filename: 'jane.md', mime: 'text/markdown', text: LINE_CV });
      assert.equal(res.homepage.preserved, true);
      assert.equal(res.homepage.homepageWritten, false);
      assert.equal(await fs.readFile(path.join(root2, 'docs', 'index.html'), 'utf8'), '<!doctype html><h1>My custom site</h1>');
      const hub = await generateCourseHub(root2);
      assert.equal(hub.homepageSource, 'preserved');
      assert.equal(await fs.readFile(path.join(root2, 'docs', 'index.html'), 'utf8'), '<!doctype html><h1>My custom site</h1>');
    } finally { await fs.rm(root2, { recursive: true, force: true }); }
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});


test('saveInstructorDetails: persists name/position/department/domain/email and rebuilds homepage', async () => {
  const root = await fixture();
  try {
    const out = await saveInstructorDetails(root, {
      name: 'Dr. Jane Doe',
      position: 'Associate Professor',
      department: 'Computer Science & Engineering',
      affiliation: 'Example University',
      domain: 'Algorithms & Distributed Systems',
      email: 'jane@example.edu',
      location: 'Srinagar, India',
      website: 'https://janedoe.example.edu',
    });
    assert.equal(out.ok, true);
    assert.equal(out.instructor.name, 'Dr. Jane Doe');
    assert.equal(out.instructor.position, 'Associate Professor');
    assert.equal(out.instructor.department, 'Computer Science & Engineering');
    assert.equal(out.instructor.affiliation, 'Example University');
    assert.equal(out.instructor.domain, 'Algorithms & Distributed Systems');
    assert.equal(out.instructor.email, 'jane@example.edu');
    assert.equal(out.instructor.website, 'https://janedoe.example.edu');

    const stored = await getProfile(root);
    assert.equal(stored.hasProfile, true);
    assert.equal(stored.profile.name, 'Dr. Jane Doe');
    assert.equal(stored.profile.role, 'Associate Professor (Computer Science & Engineering)');
    assert.ok(stored.profile.links.some((l) => l.href === 'https://janedoe.example.edu'));

    const home = await fs.readFile(path.join(root, 'docs/index.html'), 'utf8');
    assert.match(home, /Dr\. Jane Doe/);
    assert.match(home, /Associate Professor/);
    assert.match(home, /Computer Science &amp; Engineering/);
    assert.match(home, /Algorithms &amp; Distributed Systems/);
    assert.match(home, /jane@example\.edu/);

    await assert.rejects(() => saveInstructorDetails(root, { name: '' }), (e) => e.status === 400 && /name is required/i.test(e.message));
    await assert.rejects(() => saveInstructorDetails(root, { name: 'X', email: 'not-an-email' }), (e) => e.status === 400 && /valid email/i.test(e.message));
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('instructor details are injected into generated material prompts', async () => {
  const root = await fixture();
  try {
    await saveInstructorDetails(root, {
      name: 'Dr. Jane Doe', position: 'Associate Professor', department: 'Computer Science & Engineering',
      affiliation: 'Example University', domain: 'Algorithms', email: 'jane@example.edu',
    });
    const details = getInstructorDetailsSync(root);
    assert.equal(details.name, 'Dr. Jane Doe');
    const prompt = buildPrompt('create-lecture', { courseCode: 'CSX', lecture: '01-intro', instructor: details });
    assert.match(prompt, /INSTRUCTOR DETAILS/);
    assert.match(prompt, /Name \/ \\author: Dr\. Jane Doe/);
    assert.match(prompt, /\\author\{Dr\. Jane Doe\}/);
    assert.match(prompt, /\\institute\{Associate Professor/);
    assert.match(prompt, /Computer Science & Engineering/);
    assert.match(prompt, /jane@example\.edu/);
    assert.match(prompt, /Algorithms/);

    // Every material workflow gets the same identity block.
    for (const wf of ['lecture-notes', 'create-assignment', 'coding-assignment', 'lab-manual', 'competitive-exam-questions', 'explainer-video', 'build-week', 'quality-autofix']) {
      const w = buildPrompt(wf, { courseCode: 'CSX', lecture: '01-intro', instructor: details });
      assert.match(w, /Dr\. Jane Doe/, wf);
    }
    // Without details the prompt stays unchanged.
    const plain = buildPrompt('create-lecture', { courseCode: 'CSX', lecture: '01-intro' });
    assert.doesNotMatch(plain, /INSTRUCTOR DETAILS/);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('applyExisting updates author/institute in existing .tex materials safely', async () => {
  const root = await fixture();
  try {
    const slide = path.join(root, 'Slides/CSX/01-intro.tex');
    await fs.writeFile(slide, '\\documentclass[aspectratio=169,11pt]{beamer}\n\\title{Intro}\n\\author{DBMS Course Team}\n\\date{\\today}\n');
    const sol = path.join(root, 'Assignments/CSX/01-intro-solutions.tex');
    await fs.writeFile(sol, '\\documentclass[11pt]{article}\n\\author{DBMS Course Team --- Instructor Use Only}\n\\date{\\today}\n');

    const out = await saveInstructorDetails(root, {
      name: 'Dr. Jane Doe', position: 'Associate Professor', department: 'Computer Science & Engineering',
      affiliation: 'Example University', email: 'jane@example.edu', applyExisting: true,
    });
    assert.equal(out.materials.updated, 2);

    const slideOut = await fs.readFile(slide, 'utf8');
    assert.match(slideOut, /\\author\{Dr\. Jane Doe\}/);
    assert.match(slideOut, /\\institute\{Associate Professor \$\\cdot\$ Computer Science \\& Engineering \$\\cdot\$ Example University/);
    assert.match(slideOut, /jane@example\.edu/);
    assert.ok(slideOut.includes('Example University\\\\[1pt]'), 'LaTeX line break must be exactly two backslashes');
    assert.ok(!slideOut.includes('\\\\\\\\[1pt]'), 'no quadruple backslash in institute');
    assert.doesNotMatch(slideOut, /DBMS Course Team/);

    const solOut = await fs.readFile(sol, 'utf8');
    assert.match(solOut, /\\author\{Dr\. Jane Doe --- Instructor Use Only/);
    assert.doesNotMatch(solOut, /DBMS Course Team/);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});
