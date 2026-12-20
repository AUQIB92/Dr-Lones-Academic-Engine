import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  lectureKeyFromFilename, listCourses, getCourseDetail, getLectureSchedule, publishCourse, publishedCourseFiles, assertCourseCode, ensureCourseFolder,
} from './courses.js';
import { releaseReview, scanQuality } from './quality.js';
import { getProfile } from './profile.js';
import { HttpError } from './security.js';
import { MATERIAL_TYPE_BY_KIND, courseMaterialFilename, syllabusFilename, safeFileToken } from './naming.js';

/**
 * Built-in AcadEng Course Hub builder — writes a static GitHub Pages site into
 * <workspace>/docs/ using the SAME scholarly field-manual template as the
 * portfolio docs/ (navbar, hero, ribbon, rail items, tiles, footer) but with
 * the courseware palette (Oxford indigo + copper) from hub-template.css.
 *
 *   docs/index.html                      (instructor homepage from uploaded CV,
 *                                         or a courseware landing when no CV)
 *   docs/courses/<code>/index.html       (course hub: syllabus, unit-wise
 *                                         schedule, every lecture's materials)
 *   docs/courses/<code>/syllabus.md      (copy of syllabi/<CODE>.md)
 *   docs/CV/<file>                       (uploaded CV, linked from homepage)
 *   docs/assets/courseware.css           (template stylesheet, courseware colours)
 *   docs/.nojekyll                       (serve folders directly on Pages)
 * plus student-safe PDFs copied by publishCourse() (slides, notes, assignments,
 * exam practice, labs, videos). Answer keys never enter docs/.
 */

const HERE = path.dirname(fileURLToPath(import.meta.url));
const LANDING_MARKER = '<!-- ae-hub-index -->';
const HOMEPAGE_MARKER = '<!-- ae-homepage -->';
const CSS_HREF = '../../assets/courseware.css';
const FAVICON = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%230D3C4B'/%3E%3Ctext x='32' y='45' font-family='Avenir Next,Helvetica,Arial,sans-serif' font-size='34' font-weight='700' fill='%2369C4BB' text-anchor='middle'%3EA%3C/text%3E%3C/svg%3E";
const THEME_COLOR = '#0D3C4B';
const GLYPHS = ['&para;', '&dagger;', '&lowast;', '&sect;', '&loz;', '&part;'];
const PROJECT = 'AcadEng';

let cachedCss = null;
async function loadCoursewareCss() {
  if (cachedCss) return cachedCss;
  cachedCss = await fs.readFile(path.join(HERE, 'hub-template.css'), 'utf8');
  return cachedCss;
}

function esc(s) {
  return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function trimText(s, max) {
  const t = String(s || '').replace(/\s+/g, ' ').trim();
  if (t.length <= max) return t;
  const cut = t.slice(0, max);
  const dot = cut.lastIndexOf('. ');
  if (dot > max * 0.55) return cut.slice(0, dot + 1);
  return `${cut.replace(/\s+\S*$/, '')}…`;
}

const TEMPLATE_SCRIPT = `  <script>
    document.getElementById('year').textContent = new Date().getFullYear();
    const toggle = document.getElementById('menuToggle');
    const links = document.getElementById('navLinks');
    if (toggle && links) {
      toggle.addEventListener('click', () => {
        const open = links.classList.toggle('active');
        toggle.classList.toggle('active', open);
        toggle.setAttribute('aria-expanded', open);
        document.body.classList.toggle('menu-open', open);
      });
      links.querySelectorAll('a').forEach(a => a.addEventListener('click', () => {
        links.classList.remove('active'); toggle.classList.remove('active');
        toggle.setAttribute('aria-expanded', 'false'); document.body.classList.remove('menu-open');
      }));
    }
    const nav = document.getElementById('topnav');
    const progress = document.getElementById('navProgress');
    const totop = document.querySelector('.to-top');
    addEventListener('scroll', () => {
      if (nav) nav.classList.toggle('scrolled', scrollY > 8);
      if (totop) totop.classList.toggle('visible', scrollY > 520);
      if (progress) {
        const max = document.documentElement.scrollHeight - innerHeight;
        progress.style.transform = 'scaleX(' + (max > 0 ? Math.min(scrollY / max, 1) : 0) + ')';
      }
    }, { passive: true });
    if (totop) totop.addEventListener('click', (e) => { e.preventDefault(); scrollTo({ top: 0, behavior: 'smooth' }); });
    const fill = document.querySelector('.ribbon .fill');
    if (fill) {
      const io = new IntersectionObserver((entries) => {
        entries.forEach(e => { if (e.isIntersecting) { fill.style.width = fill.dataset.fill + '%'; io.unobserve(e.target); } });
      }, { threshold: 0.4 });
      io.observe(fill.closest('.ribbon'));
    }
  </script>`;

function navbar({ brandHref, brandLabel, brandMark = 'AL', links, cta }) {
  return `  <nav class="navbar" id="topnav">
    <div class="container navbar-inner">
      <a class="brand" href="${esc(brandHref)}"><span class="mark">${esc(brandMark)}</span>${esc(brandLabel)}</a>
      <button class="menu-toggle" id="menuToggle" aria-label="Toggle navigation menu" aria-expanded="false">
        <span class="bar"></span><span class="bar"></span><span class="bar"></span>
      </button>
      <div class="nav-links" id="navLinks">
        ${links.map((l) => `<a href="${esc(l.href)}"${l.download ? ` download="${esc(l.download)}"` : ''}>${esc(l.label)}</a>`).join('\n        ')}
        ${cta ? `<a href="${esc(cta.href)}" class="cta"${cta.download ? ` download="${esc(cta.download)}"` : ''}>${esc(cta.label)}</a>` : ''}
      </div>
    </div>
    <div class="nav-progress" id="navProgress"></div>
  </nav>`;
}

function footer({ wordmark, tagline, columns, bottomLeft, bottomRight }) {
  return `  <footer class="footer">
    <div class="container">
      <div class="footer-grid">
        <div class="footer-brand">
          <p class="footer-wordmark">${esc(wordmark)}</p>
          <p class="footer-tagline">${esc(tagline)}</p>
        </div>
        ${columns.map((c) => `<div>
          <p class="footer-heading">${esc(c.heading)}</p>
          <ul class="footer-nav">
            ${c.links.map((l) => `<li><a href="${esc(l.href)}"${l.download ? ` download="${esc(l.download)}"` : ''}>${esc(l.label)}</a></li>`).join('\n            ')}
          </ul>
        </div>`).join('\n        ')}
      </div>
      <div class="footer-bottom">
        <p>${bottomLeft}</p>
        <p>${esc(bottomRight)}</p>
      </div>
    </div>
  </footer>`;
}

function pageShell({ prefix = '', title, description, cssHref, navHtml, body, footerHtml }) {
  return `${prefix}<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>${esc(title)}</title>
  <meta name="description" content="${esc(description)}">
  <meta name="theme-color" content="${THEME_COLOR}">
  <link rel="icon" href="${FAVICON}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inria+Serif:ital,wght@0,400;0,700;1,400&family=Inria+Sans:wght@400;600;700&family=JetBrains+Mono:wght@400;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="${cssHref}">
</head>
<body>
  <a class="skip-link" href="#main">Skip to content</a>
${navHtml}
${body}
${footerHtml}
  <a class="to-top" href="#" aria-label="Back to top">&uarr;</a>
${TEMPLATE_SCRIPT}
</body>
</html>
`;
}

/* ------------------------------------------------------------------ */
/* Data helpers                                                        */
/* ------------------------------------------------------------------ */

const MATERIAL_LABEL = { slides: 'Slides', notes: 'Notes', assignments: 'Assignment', labs: 'Lab', exam: 'Practice', videos: 'Video' };
const MATERIAL_RANK = { slides: 1, notes: 2, assignments: 3, labs: 4, exam: 5, videos: 6 };

function kindFromDest(dest) {
  const p = String(dest || '');
  if (p.includes('/slides/')) return 'slides';
  if (p.includes('/notes/')) return 'notes';
  if (p.includes('/assignments/')) return 'assignments';
  if (p.includes('/competitive-exam/')) return 'exam';
  if (p.includes('/labs/')) return 'labs';
  if (p.includes('/videos/')) return 'videos';
  return 'other';
}

function materialLabel(m) {
  const base = MATERIAL_LABEL[kindFromDest(m.dest)] || 'Download';
  const ext = path.extname(m.dest).toLowerCase();
  return ext === '.html' || ext === '.htm' ? `${base} (Web)` : base;
}

function lectureNumFromFile(file) {
  const m = String(file || '').match(/^(\d{1,3})/);
  if (!m) return null;
  return String(Number(m[1]));
}

/** Pull a course blurb from the syllabus (Course description section or first paragraph). */
async function extractCourseBlurb(repoRoot, code, fallback) {
  try {
    const md = await fs.readFile(path.join(repoRoot, 'syllabi', `${code}.md`), 'utf8');
    const m = md.match(/^##\s+Course description\s*\n+([\s\S]*?)(?:\n##\s|\n*$)/im);
    if (m) {
      const text = m[1].split('\n').map((l) => l.replace(/^>\s?/, '').trim()).filter(Boolean)
        .join(' ').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1').replace(/[*_`]/g, '').trim();
      if (text.length > 24 && !/^TODO/i.test(text)) return text.slice(0, 300);
    }
    const lines = md.split('\n').map((l) => l.replace(/^>\s?/, '').trim())
      .filter((l) => l && !/^#/.test(l) && !/^\|/.test(l) && !/^[-*]{3,}$/.test(l) && !/^TODO/i.test(l) && !/^Level:|^B\.Tech|^Undergraduate|^Postgraduate|^Instructor:|^Institution:/i.test(l));
    if (lines[0] && lines[0].length > 24) return lines[0].replace(/[*_`]/g, '').slice(0, 300);
  } catch { /* no syllabus */ }
  return fallback;
}

function materialsForLecture(byLecture, num) {
  const raw = byLecture.get(String(num)) || [];
  return [...raw].sort((a, b) => (MATERIAL_RANK[kindFromDest(a.dest)] || 9) - (MATERIAL_RANK[kindFromDest(b.dest)] || 9));
}

/* ------------------------------------------------------------------ */
/* Instructor homepage (CV-driven, template markup)                    */
/* ------------------------------------------------------------------ */

function initials(name) {
  const tokens = String(name || '').replace(/\b(dr|prof|mr|mrs|ms|phd)\.?\b/gi, '').trim().split(/\s+/).filter(Boolean);
  if (!tokens.length) return 'AL';
  const first = tokens[0][0] || '';
  const last = tokens.length > 1 ? tokens[tokens.length - 1][0] : (tokens[0][1] || '');
  return `${first}${last}`.toUpperCase().slice(0, 2) || 'AL';
}

function shortRole(role) {
  return String(role || '').replace(/\s*\([^)]*\)\s*/g, ' ').replace(/\s+/g, ' ').trim();
}

function departmentOf(role) {
  const m = String(role || '').match(/\(([^)]+)\)/);
  return m ? m[1].trim() : '';
}

function degreeShort(degree) {
  const d = String(degree || '');
  const m = d.match(/\b(ph\.?\s?d|m\.?\s?tech|b\.?\s?tech|mba|msc|bsc|m\.?s\.?|b\.?s\.?|master[^,]*|bachelor[^,]*)\b/i);
  if (!m) return d.split(/\s+/).slice(0, 3).join(' ');
  const raw = m[1].toLowerCase().replace(/[.\s]/g, '');
  const map = { phd: 'PhD', mtech: 'M.Tech', btech: 'B.Tech', mba: 'MBA', msc: 'MSc', bsc: 'BSc', ms: 'MS', bs: 'BS' };
  return map[raw] || m[1].replace(/\b\w/g, (c) => c.toUpperCase());
}

function fmtPeriod(period) {
  return esc(period).replace(/\s+[–—-]\s+/g, ' &mdash; ');
}

async function homeCourseCards(repoRoot) {
  const all = await listCourses(repoRoot);
  const out = [];
  for (let i = 0; i < all.length; i++) {
    const c = all[i];
    let schedule = null;
    try { schedule = await getLectureSchedule(repoRoot, c.code); } catch { /* optional */ }
    const blurb = await extractCourseBlurb(
      repoRoot, c.code,
      `Lecture schedule, slides, notes, assignments, labs and practice sets for ${c.title}.`,
    );
    out.push({
      code: c.code,
      title: c.title,
      slug: c.code.toLowerCase(),
      hasSyllabus: c.hasSyllabus,
      blurb,
      units: schedule?.exists ? (schedule.units?.length || 0) : 0,
      lectures: schedule?.exists ? (schedule.total || 0) : 0,
      glyph: GLYPHS[i % GLYPHS.length],
    });
  }
  return out;
}

function buildHomepageHtml(profile, courses) {
  const name = profile.name || 'Instructor';
  const role = profile.role || '';
  const roleShort = shortRole(role);
  const affiliation = profile.affiliation || '';
  const location = profile.location || '';
  const dept = profile.department || departmentOf(role);
  const domain = profile.domain || profile.headline || '';
  const links = Array.isArray(profile.links) ? profile.links : [];
  const experience = Array.isArray(profile.experience) ? profile.experience : [];
  const education = Array.isArray(profile.education) ? profile.education : [];
  const publications = Array.isArray(profile.publications) ? profile.publications : [];
  const awards = Array.isArray(profile.awards) ? profile.awards : [];
  const interests = Array.isArray(profile.interests) ? profile.interests : [];
  const mark = initials(name);
  const cvUrl = profile.cv?.url || '';
  const date = new Date().toISOString().slice(0, 10);

  // ---- nav ---------------------------------------------------------------
  const navLinks = [{ href: '#about', label: 'About' }];
  if (experience.length) navLinks.push({ href: '#experience', label: 'Experience' });
  if (education.length) navLinks.push({ href: '#education', label: 'Education' });
  navLinks.push({ href: '#courses', label: 'Courses' });
  if (interests.length || publications.length) navLinks.push({ href: '#research', label: 'Research' });
  const navHtml = navbar({
    brandHref: './', brandLabel: name, brandMark: mark,
    links: navLinks,
    cta: { href: '#contact', label: 'Contact' },
  });

  // ---- hero --------------------------------------------------------------
  const eyebrowBits = [dept || domain, affiliation].filter(Boolean).map(esc).join(' &middot; ') || 'Courseware';
  const chipList = [];
  const addChip = (c) => {
    const t = String(c || '').trim();
    if (t && !chipList.some((x) => x.toLowerCase() === t.toLowerCase())) chipList.push(t);
  };
  addChip(roleShort);
  addChip(affiliation);
  if (domain && domain !== roleShort) addChip(domain);
  for (const h of (profile.highlights || []).slice(0, 2)) addChip(h);
  for (const i of interests.slice(0, 2)) if (chipList.length < 4) addChip(i);
  const chips = chipList.slice(0, 4).map((c) => `<span class="chip-glass">${esc(c)}</span>`).join('\n        ');

  const hero = `  <header class="hero hero-photo hero-photo--home">
    <div class="hero-frame" aria-hidden="true"></div>
    <div class="hero-content">
      <p class="hero-eyebrow">${eyebrowBits}</p>
      <h1>${esc(name)}</h1>
      <p class="hero-tagline">${esc(profile.tagline || profile.headline || '')}</p>
      <div class="hero-chips">
        ${chips}
      </div>
      <div class="hero-cta">
        <a href="#courses" class="btn btn-glass">Explore my courses</a>
        <a href="#contact" class="btn btn-glass">Get in touch</a>
      </div>
    </div>
  </header>`;

  // ---- at a glance strip -------------------------------------------------
  const glance = [];
  if (affiliation) glance.push({ b: affiliation, s: roleShort || dept || 'Faculty' });
  if (education[0]) glance.push({ b: degreeShort(education[0].degree), s: education[0].institution || 'Education' });
  if (publications.length) glance.push({ b: String(publications.length), s: publications.length === 1 ? 'Publication' : 'Publications' });
  if (experience.length) glance.push({ b: String(experience.length), s: experience.length === 1 ? 'Appointment' : 'Appointments' });
  if (awards.length) glance.push({ b: String(awards.length), s: awards.length === 1 ? 'Honor & award' : 'Honors & awards' });
  if (!glance.length && profile.email) glance.push({ b: 'Open', s: 'Course materials' });
  const strip = `  <section class="strip" aria-label="At a glance">
    <div class="container">
      <p class="strip-label"><span>At a glance</span></p>
      <ul class="strip-row">
        ${glance.slice(0, 5).map((g) => `<li><b>${esc(g.b)}</b><span>${esc(g.s)}</span></li>`).join('\n        ')}
      </ul>
    </div>
  </section>`;

  // ---- sections ----------------------------------------------------------
  let sectionNo = 0;
  const eyebrow = (label) => `&sect; ${String(++sectionNo).padStart(2, '0')} &middot; ${label}`;
  let sectionsHtml = '';

  // 1. About
  const aboutText = String(profile.about || '').trim() || `${name} teaches and publishes course materials here.`;
  const aboutParas = aboutText.split(/\n{2,}/).map((p) => p.trim()).filter(Boolean);
  const facts = [];
  if (role) facts.push(['Position', role]);
  if (dept) facts.push(['Department', dept]);
  if (affiliation) facts.push(['Institution', affiliation]);
  if (location) facts.push(['Location', location]);
  if (interests.length) facts.push(['Focus', interests.slice(0, 3).join(' · ')]);
  else if (domain) facts.push(['Domain', domain]);
  if (education[0]) facts.push(['Education', `${degreeShort(education[0].degree)}, ${education[0].institution || ''}`.replace(/,\s*$/, '')]);
  if (profile.email) facts.push(['Email', `<a href="mailto:${esc(profile.email)}">${esc(profile.email)}</a>`, true]);
  facts.push(['Courses published', `<a href="#courses">${courses.length} course${courses.length === 1 ? '' : 's'}</a>`, true]);

  sectionsHtml += `  <section id="about" class="section">
    <div class="container">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Orientation')}</p>
        <h2 class="section-title">About</h2>
      </div>
      <div class="grid-2">
        <div class="prose dropcap">
          ${aboutParas.map((p) => `<p>${esc(p)}</p>`).join('\n          ')}
          ${profile.quote ? `<blockquote class="pullquote">&ldquo;${esc(profile.quote)}&rdquo;</blockquote>` : ''}
        </div>
        <aside class="card card-highlight">
          <h3>Field notes</h3>
          <ul class="facts">
            ${facts.map(([k, v, raw]) => `<li><span>${esc(k)}</span><b>${raw ? v : esc(v)}</b></li>`).join('\n            ')}
          </ul>
        </aside>
      </div>
    </div>
  </section>`;

  // 2. Experience
  if (experience.length) {
    const items = experience.map((e) => {
      const current = /present|current|now/i.test(e.period || '');
      const orgLine = [e.org, e.location].filter(Boolean).join(' · ');
      return `        <div class="rail-item">
          ${e.period ? `<span class="badge">${fmtPeriod(e.period)}</span>` : ''}
          ${current ? '<span class="badge badge-accent">Current</span>' : ''}
          <div class="rail-body">
            <h3 class="rail-title">${esc(e.role)}</h3>
            ${orgLine ? `<p class="rail-org">${esc(orgLine)}</p>` : ''}
            ${e.text ? `<p class="rail-text">${esc(e.text)}</p>` : ''}
          </div>
        </div>`;
    }).join('\n');
    sectionsHtml += `

  <section id="experience" class="section">
    <div class="container">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Appointments')}</p>
        <h2 class="section-title">Experience</h2>
      </div>
      <div class="rail">
${items}
      </div>
    </div>
  </section>`;
  }

  // 3. Education
  if (education.length) {
    const items = education.map((e) => {
      const orgLine = [e.institution, e.location].filter(Boolean).join(' · ');
      return `        <div class="rail-item">
          ${e.period ? `<span class="badge">${fmtPeriod(e.period)}</span>` : ''}
          <div class="rail-body">
            <h3 class="rail-title">${esc(e.degree)}</h3>
            ${orgLine ? `<p class="rail-org">${esc(orgLine)}</p>` : ''}
            ${e.text ? `<p class="rail-text">${esc(e.text)}</p>` : ''}
          </div>
        </div>`;
    }).join('\n');
    sectionsHtml += `

  <section id="education" class="section">
    <div class="container">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Education')}</p>
        <h2 class="section-title">Academic background</h2>
      </div>
      <div class="rail">
${items}
      </div>
    </div>
  </section>`;
  }

  // 4. Courses
  const tiles = courses.map((c) => `        <a class="tile" href="courses/${esc(c.slug)}/" data-glyph="${c.glyph}">
          <span class="kicker">${esc(c.code)}</span>
          <h3>${esc(c.title)}</h3>
          <p>${esc(trimText(c.blurb, 210))}</p>
          <span class="meta">
            ${c.lectures ? `<span class="badge">${c.units ? `${c.units} unit${c.units === 1 ? '' : 's'} · ` : ''}${c.lectures} lecture${c.lectures === 1 ? '' : 's'}</span>` : ''}
            ${c.hasSyllabus ? '<span class="badge">Syllabus included</span>' : ''}
            <span class="badge">Open materials</span>
          </span>
          <span class="go">Open course hub</span>
        </a>`).join('\n');
  sectionsHtml += `

  <section id="courses" class="section">
    <div class="container">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Teaching')}</p>
        <h2 class="section-title">Courses I am currently teaching</h2>
      </div>
      ${courses.length ? `<div class="cards">\n${tiles}\n      </div>` : '<div class="alert"><p>No courses yet — upload a syllabus in the Studio to create your first course hub.</p></div>'}
    </div>
  </section>`;

  // 5. Research & writing
  if (interests.length || publications.length) {
    let researchHtml = '';
    if (interests.length) {
      researchHtml += `      <div style="display:flex;flex-wrap:wrap;gap:.5rem;margin-bottom:1.6rem">
        ${interests.map((i) => `<span class="badge badge-accent">${esc(i)}</span>`).join('\n        ')}
      </div>`;
    }
    const pubs = publications.slice(0, 8);
    if (pubs.length) {
      researchHtml += '\n' + pubs.map((p) => `      <div class="pub">
        <div class="yr">${esc(p.year || '—')}</div>
        <div>
          <h3>${esc(p.title)}</h3>
          ${p.venue ? `<div class="venue">${esc(p.venue)}</div>` : ''}
        </div>
      </div>`).join('\n');
      if (publications.length > pubs.length) {
        researchHtml += `\n      <p style="margin-top:1.2rem">Showing ${pubs.length} of ${publications.length} publications — the full list is in the <a href="${esc(cvUrl || '#contact')}"${cvUrl ? ' target="_blank" rel="noopener"' : ''}>CV</a>.</p>`;
      }
    }
    sectionsHtml += `

  <section id="research" class="section">
    <div class="container">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Scholarship')}</p>
        <h2 class="section-title">Research &amp; writing</h2>
      </div>
${researchHtml}
    </div>
  </section>`;
  }

  // 6. Honors & awards
  if (awards.length) {
    const items = awards.slice(0, 6).map((a) => `        <div class="rail-item">
          ${a.year ? `<span class="badge">${esc(a.year)}</span>` : ''}
          <div class="rail-body">
            <h3 class="rail-title">${esc(a.title)}</h3>
          </div>
        </div>`).join('\n');
    sectionsHtml += `

  <section id="awards" class="section">
    <div class="container">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Recognition')}</p>
        <h2 class="section-title">Honors &amp; awards</h2>
      </div>
      <div class="rail">
${items}
      </div>
    </div>
  </section>`;
  }

  // 7. Contact
  const contactButtons = [];
  if (profile.email) contactButtons.push(`<a class="btn btn-glass" href="mailto:${esc(profile.email)}">Email me</a>`);
  for (const l of links) contactButtons.push(`<a class="btn btn-glass" href="${esc(l.href)}" target="_blank" rel="noopener">${esc(l.label)}</a>`);
  if (cvUrl) contactButtons.push(`<a class="btn btn-glass" href="${esc(cvUrl)}" target="_blank" rel="noopener">CV</a>`);
  sectionsHtml += `

  <section id="contact" class="section">
    <div class="container">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Correspondence')}</p>
        <h2 class="section-title">Contact</h2>
      </div>
      <div class="contact-band">
        <h2>Let&rsquo;s talk about teaching and computing</h2>
        <p>Students, instructors, and collaborators are always welcome — whether you have a question about the material, want to adapt a course, or have an idea to discuss.${profile.email ? ` Email: ${esc(profile.email)}.` : ''}</p>
        <div class="hero-cta">
          ${contactButtons.join('\n          ')}
        </div>
      </div>
    </div>
  </section>`;

  const body = `${hero}

${strip}

  <main id="main">
${sectionsHtml}
  </main>`;

  // ---- footer ------------------------------------------------------------
  const footerCols = [];
  footerCols.push({
    heading: 'Teaching',
    links: [
      ...courses.slice(0, 6).map((c) => ({ href: `courses/${c.slug}/`, label: `${c.code} Course Hub` })),
      ...(courses.length ? [] : [{ href: '#courses', label: 'Courses' }]),
    ],
  });
  const connect = [];
  if (profile.email) connect.push({ href: `mailto:${profile.email}`, label: 'Email' });
  for (const l of links.slice(0, 5)) connect.push({ href: l.href, label: l.label });
  if (cvUrl) connect.push({ href: cvUrl, label: 'Download CV' });
  if (connect.length) footerCols.push({ heading: 'Connect', links: connect });

  const footerHtml = footer({
    wordmark: name,
    tagline: `${roleShort || 'Instructor'}${affiliation ? ` at ${affiliation}` : ''}. Course materials published openly — reuse, adapt, and improve them.`,
    columns: footerCols,
    bottomLeft: `&copy; <span id="year"></span> ${esc(name)}.`,
    bottomRight: `Published from the courseware folder via GitHub Pages · Updated ${date}`,
  });

  return pageShell({
    prefix: `${HOMEPAGE_MARKER}\n`,
    title: `${name}${affiliation ? ` — ${affiliation}` : ''} · Courseware`,
    description: `${name}${role ? `, ${roleShort || role}` : ''}${affiliation ? ` at ${affiliation}` : ''} — course hubs, lecture materials and publications.`,
    cssHref: 'assets/courseware.css', navHtml, body, footerHtml,
  });
}

/**
 * Generate the instructor homepage (docs/index.html) from Courseware/profile.json.
 * Never replaces a custom hand-written homepage (unless force: true) — only our
 * own generated pages (markers) or a missing index.html.
 */
export async function generateInstructorHomepage(repoRoot, { force = false } = {}) {
  const { hasProfile, profile } = await getProfile(repoRoot);
  if (!hasProfile || !profile) throw new HttpError(400, 'Upload a CV first — the courseware homepage is generated from your CV.');

  const docs = path.join(repoRoot, 'docs');
  await fs.mkdir(path.join(docs, 'assets'), { recursive: true });
  await fs.writeFile(path.join(docs, 'assets', 'courseware.css'), await loadCoursewareCss(), 'utf8');
  await fs.writeFile(path.join(docs, '.nojekyll'), '', 'utf8');

  const landingPath = path.join(docs, 'index.html');
  let existing = '';
  try { existing = await fs.readFile(landingPath, 'utf8'); } catch { /* missing */ }
  const isOurs = !existing.trim() || existing.includes(LANDING_MARKER) || existing.includes(HOMEPAGE_MARKER);
  if (!isOurs && !force) {
    return {
      ok: true, homepageWritten: false, preserved: true, source: 'custom',
      path: 'docs/index.html', generated: ['docs/assets/courseware.css', 'docs/.nojekyll'],
    };
  }

  const courses = await homeCourseCards(repoRoot);
  await fs.writeFile(landingPath, buildHomepageHtml(profile, courses), 'utf8');
  return {
    ok: true, homepageWritten: true, preserved: false, source: 'cv',
    path: 'docs/index.html',
    generated: ['docs/index.html', 'docs/assets/courseware.css', 'docs/.nojekyll'],
    profile: { name: profile.name, role: profile.role, affiliation: profile.affiliation || '' },
    courses: courses.map((c) => ({ code: c.code, title: c.title, slug: c.slug, lectures: c.lectures, units: c.units })),
  };
}

/* ------------------------------------------------------------------ */
/* Course hub page (template markup)                                   */
/* ------------------------------------------------------------------ */

async function buildCoursePage(repoRoot, code, copied, profile = null) {
  const detail = await getCourseDetail(repoRoot, code);
  let schedule = null;
  try { schedule = await getLectureSchedule(repoRoot, code); } catch { /* optional */ }
  const hasSchedule = Boolean(schedule?.exists && schedule.units?.length);
  const title = detail.title || code;
  const blurb = await extractCourseBlurb(
    repoRoot, code,
    `Lecture schedule, slides, notes, assignments and practice sets for ${title} — published from the courseware folder.`,
  );
  const brandMark = profile?.name ? initials(profile.name) : 'AL';

  // Group published files by lecture number (from the copied manifest only).
  const byLecture = new Map();
  for (const m of copied) {
    if (!m.dest.startsWith('docs/')) continue;
    const href = m.dest.slice('docs/'.length);
    const num = lectureNumFromFile(path.basename(m.dest));
    const key = num || 'misc';
    if (!byLecture.has(key)) byLecture.set(key, []);
    byLecture.get(key).push({ ...m, href });
  }

  const units = hasSchedule ? schedule.units : null;
  const lectureCount = hasSchedule ? schedule.total : detail.lectures.length;
  const sylDownload = syllabusFilename(code);

  /** Convention download filename: <COURSE>_<LecNo>_<MaterialType>.<ext> */
  const materialDownloadName = (num, m) => {
    const kind = kindFromDest(m.dest);
    const type = MATERIAL_TYPE_BY_KIND[kind] || materialLabel(m).replace(/\s*\(Web\)$/i, '').replace(/\s+/g, '_');
    return courseMaterialFilename({
      courseCode: safeFileToken(code),
      lectureNumber: num,
      materialType: type,
      ext: path.extname(m.dest),
    });
  };

  const railItem = ({ num, label, titleText, subtopics, readings, deliverable }) => {
    const mats = materialsForLecture(byLecture, num);
    const actions = mats.map((m, i) => {
      const lbl = materialLabel(m);
      const ext = path.extname(m.dest).toLowerCase();
      const web = ext === '.html' || ext === '.htm';
      const download = materialDownloadName(num, m);
      return `<a class="btn-sm${i === 0 ? '' : ' ghost'}" href="../../${esc(m.href)}" download="${esc(download)}" rel="noopener">${esc(lbl)}${web ? '' : ' &darr;'}</a>`;
    }).join('\n            ');
    return `        <div class="rail-item">
          <span class="badge">${esc(label)}</span>
          ${mats.length ? '<span class="badge badge-accent">Published</span>' : '<span class="badge badge-muted">Planned</span>'}
          ${actions ? `<div class="rail-actions">\n            ${actions}\n          </div>` : ''}
          <div class="rail-body">
            <h3 class="rail-title">${esc(titleText)}</h3>
            ${subtopics ? `<p class="rail-text">${esc(subtopics)}</p>` : ''}
            ${readings && readings !== '—' ? `<div class="rail-readings"><h5>Anchor readings</h5><ul><li>${esc(readings)}</li></ul></div>` : ''}
            ${deliverable && deliverable !== '—' ? `<p class="rail-text"><strong>Deliverable:</strong> ${esc(deliverable)}</p>` : ''}
          </div>
        </div>`;
  };

  let sectionNo = 0;
  const eyebrow = (label) => `&sect; ${String(++sectionNo).padStart(2, '0')} &middot; ${label}`;

  // Progress ribbon (how many lectures have at least one published material)
  const lectureNums = units
    ? units.flatMap((u) => u.lectures.map((l) => String(Number(l.number))))
    : detail.lectures.map((l) => String(Number(l.number)));
  const publishedLectures = lectureNums.filter((n) => (byLecture.get(n) || []).length > 0).length;
  const pct = lectureCount > 0 ? Math.round((publishedLectures / lectureCount) * 100) : 0;

  // ---- § Syllabus: course description + unit-wise syllabus overview ------
  let unitRows = '';
  if (units) {
    unitRows = units.map((u, ui) => {
      const nums = u.lectures.map((l) => Number(l.number)).filter(Number.isFinite);
      const first = nums.length ? Math.min(...nums) : null;
      const last = nums.length ? Math.max(...nums) : null;
      const range = first !== null
        ? `Lecture ${String(first).padStart(2, '0')}${last !== first ? `–${String(last).padStart(2, '0')}` : ''} · ${u.lectures.length} lecture${u.lectures.length === 1 ? '' : 's'}`
        : `${u.lectures.length} lecture${u.lectures.length === 1 ? '' : 's'}`;
      const pub = u.lectures.filter((l) => (byLecture.get(String(Number(l.number))) || []).length > 0).length;
      return `            <tr><td><strong>Unit ${String(ui + 1).padStart(2, '0')}</strong> &middot; ${esc(u.unit)}</td><td>${esc(range)}</td><td>${pub} / ${u.lectures.length} published</td></tr>`;
    }).join('\n');
  }
  const syllabusHtml = `    <section id="syllabus" class="section">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Syllabus')}</p>
        <h2 class="section-title">Course syllabus</h2>
      </div>
      <div class="prose"><p>${esc(blurb)}</p></div>
      ${unitRows ? `<div class="table-card" style="margin-top:1.4rem">
        <table>
          <thead><tr><th>Unit</th><th>Lectures</th><th>Published</th></tr></thead>
          <tbody>
${unitRows}
          </tbody>
        </table>
      </div>` : ''}
      ${detail.hasSyllabus ? `<p style="margin-top:1.2rem"><a href="syllabus.md" class="btn-sm ghost" download="${esc(sylDownload)}">Download syllabus &darr;</a></p>` : ''}
    </section>`;

  // ---- § Unit-wise lectures, each with every published material ----------
  let lecturesHtml = '';
  if (units) {
    lecturesHtml = units.map((u, ui) => {
      const items = u.lectures.map((l) => railItem({
        num: String(Number(l.number)),
        label: `Lecture ${String(l.number).padStart(2, '0')}`,
        titleText: l.title, subtopics: l.subtopics, readings: l.readings, deliverable: l.deliverable,
      })).join('\n');
      return `    <section${ui === 0 ? ' id="lectures"' : ''} class="section">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow(`Unit ${String(ui + 1).padStart(2, '0')} · ${u.lectures.length} lecture${u.lectures.length === 1 ? '' : 's'}`)}</p>
        <h2 class="section-title">${esc(u.unit)}</h2>
      </div>
      <div class="rail">
${items}
      </div>
    </section>`;
    }).join('\n\n');
  } else if (detail.lectures.length) {
    lecturesHtml = `    <section id="lectures" class="section">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Session schedule')}</p>
        <h2 class="section-title">Weekly lectures</h2>
      </div>
      <div class="rail">
${detail.lectures.map((l) => railItem({ num: String(Number(l.number)), label: `Lecture ${esc(l.number)}`, titleText: l.title, subtopics: '', readings: '', deliverable: '' })).join('\n')}
      </div>
    </section>`;
  } else {
    lecturesHtml = `    <section id="lectures" class="section">
      <div class="section-head">
        <p class="section-eyebrow">${eyebrow('Materials')}</p>
        <h2 class="section-title">Weekly lectures</h2>
      </div>
      <div class="alert"><p>No lectures yet — build the lecture schedule and materials in the Studio, then run Build hub again.</p></div>
    </section>`;
  }

  const navHtml = navbar({
    brandHref: '../../index.html', brandLabel: `${code} · Course Hub`, brandMark,
    links: [
      { href: '../../index.html', label: 'Home' },
      { href: '#syllabus', label: 'Syllabus' },
      { href: '#lectures', label: 'Lectures' },
    ],
    cta: detail.hasSyllabus ? { href: 'syllabus.md', label: 'Syllabus ↓', download: sylDownload } : null,
  });

  const body = `  <header class="hero hero-compact">
    <div class="hero-frame" aria-hidden="true"></div>
    <div class="hero-content">
      <p class="hero-eyebrow">${esc(code)} &middot; Course hub${profile?.affiliation ? ` &middot; ${esc(profile.affiliation)}` : ''}</p>
      <h1>${esc(title)}</h1>
      <p class="hero-tagline">${esc(blurb)}</p>
      <div class="hero-chips">
        <span class="chip-glass">${lectureCount} lecture${lectureCount === 1 ? '' : 's'}</span>
        ${units ? `<span class="chip-glass">${units.length} unit${units.length === 1 ? '' : 's'}</span>` : ''}
        <span class="chip-glass">${copied.length} published material${copied.length === 1 ? '' : 's'}</span>
        <span class="chip-glass">Student-safe PDFs</span>
      </div>
      <div class="hero-cta">
        <a href="#lectures" class="btn btn-glass">Browse the weekly lectures</a>
        ${detail.hasSyllabus ? `<a href="syllabus.md" class="btn btn-glass" download="${esc(sylDownload)}">Syllabus &darr;</a>` : ''}
      </div>
    </div>
  </header>

  <main id="main" class="container" style="padding-top: 2.2rem">
    <div class="ribbon">
      <div class="row">
        <span><strong>Course progress</strong> &mdash; ${publishedLectures} of ${lectureCount} lecture${lectureCount === 1 ? '' : 's'} published</span>
        <strong>${pct}%</strong>
      </div>
      <div class="track"><div class="fill" data-fill="${pct}"></div></div>
      <p>Each lecture links its slide deck, prose notes, assignment, lab and practice set when published. Solution keys are never published.</p>
    </div>

    <div class="alert">
      <p><strong>Open materials.</strong> Student-safe PDFs only &mdash; slides, notes, assignments, labs and practice sets, published from the courseware folder. Answer keys and instructor files never appear here.</p>
    </div>

${syllabusHtml}

${lecturesHtml}
  </main>`;

  const tagline = profile?.name
    ? `Open course materials from ${profile.name}${profile.affiliation ? `, ${profile.affiliation}` : ''}. Published via GitHub Pages from the docs/ folder.`
    : 'Course materials published from the courseware folder via GitHub Pages.';

  const footerHtml = footer({
    wordmark: `${code} · ${title}`,
    tagline,
    columns: [
      { heading: 'This course', links: [
        { href: '#syllabus', label: 'Course syllabus' },
        { href: '#lectures', label: 'Weekly lectures' },
        ...(detail.hasSyllabus ? [{ href: 'syllabus.md', label: 'Syllabus file', download: sylDownload }] : []),
      ] },
      { heading: 'Courseware', links: [
        { href: '../../index.html', label: 'Instructor home' },
        { href: '../../index.html#courses', label: 'All courses' },
      ] },
    ],
    bottomLeft: `&copy; <span id="year"></span> ${esc(title)}`,
    bottomRight: `Built with ${PROJECT} · Updated ${new Date().toISOString().slice(0, 10)}`,
  });

  return pageShell({
    title: `${title} (${code}) — Course Hub`,
    description: `Lecture slides, notes, assignments, labs and practice sets for ${title} (${code}).`,
    cssHref: CSS_HREF, navHtml, body, footerHtml,
  });
}

/* ------------------------------------------------------------------ */
/* Fallback landing page (when the instructor has not uploaded a CV)   */
/* ------------------------------------------------------------------ */

function buildLandingPage(courses) {
  const navHtml = navbar({
    brandHref: './', brandLabel: 'Courseware',
    links: [{ href: '#courses', label: 'Courses' }],
    cta: null,
  });
  const tiles = courses.map((c) => `        <a class="tile" href="courses/${esc(c.slug)}/" data-glyph="&sect;">
          <span class="kicker">${esc(c.code)}</span>
          <h3>${esc(c.title)}</h3>
          <p>${c.hasSyllabus ? 'Lecture schedule, slides, notes, assignments, labs and practice sets.' : 'Course materials and lecture hub.'}</p>
          <span class="meta">
            <span class="badge">${c.hasSyllabus ? 'Syllabus included' : 'Course materials'}</span>
            <span class="badge">Open materials</span>
          </span>
          <span class="go">Open course hub</span>
        </a>`).join('\n');

  const body = `  <header class="hero hero-compact">
    <div class="hero-frame" aria-hidden="true"></div>
    <div class="hero-content">
      <p class="hero-eyebrow">Courseware &middot; Open course hubs</p>
      <h1>Courseware</h1>
      <p class="hero-tagline">Lecture slides, prose notes, assignments, labs and practice sets for every course — built from the course data folder and published via GitHub Pages.</p>
      <div class="hero-chips">
        <span class="chip-glass">${courses.length} course${courses.length === 1 ? '' : 's'}</span>
        <span class="chip-glass">Student-safe PDFs</span>
        <span class="chip-glass">Published via GitHub Pages</span>
      </div>
      <div class="hero-cta">
        <a href="#courses" class="btn btn-glass">Browse courses</a>
      </div>
    </div>
  </header>

  <main id="main" class="container" style="padding-top: 2.2rem">
    <div class="alert">
      <p><strong>Open courseware.</strong> Every material here is student-facing: slides, notes, assignments, labs and practice sets. Answer keys and private instructor files are never published.</p>
    </div>

    <section id="courses" class="section">
      <div class="section-head">
        <p class="section-eyebrow">&sect; 01 &middot; Teaching</p>
        <h2 class="section-title">Course hubs</h2>
      </div>
      ${courses.length ? `<div class="cards">\n${tiles}\n      </div>` : '<div class="alert"><p>No courses yet.</p></div>'}
    </section>
  </main>`;

  const footerHtml = footer({
    wordmark: 'Courseware',
    tagline: 'Course hubs built from the course data folder and published via GitHub Pages.',
    columns: [
      { heading: 'Courses', links: courses.slice(0, 6).map((c) => ({ href: `courses/${c.slug}/`, label: c.code })) },
      { heading: 'Courseware', links: [{ href: '#courses', label: 'All courses' }] },
    ],
    bottomLeft: '&copy; <span id="year"></span> Courseware',
    bottomRight: `Built with ${PROJECT} · Updated ${new Date().toISOString().slice(0, 10)}`,
  });

  return pageShell({
    prefix: `${LANDING_MARKER}\n`,
    title: 'Courseware — Course hubs',
    description: 'Course hubs with lecture slides, notes, assignments, labs and practice sets.',
    cssHref: 'assets/courseware.css', navHtml, body, footerHtml,
  });
}

/* ------------------------------------------------------------------ */
/* Public API                                                          */
/* ------------------------------------------------------------------ */

/**
 * Build the hub site into docs/. If `code` is given, only that course page is
 * rebuilt (other course pages are left as-is).
 *
 * Homepage rules:
 *   - with a CV profile: docs/index.html is the instructor homepage (CV)
 *   - without a CV:       docs/index.html is the courseware landing page
 *   - a custom hand-written docs/index.html is never overwritten.
 */
export async function generateCourseHub(repoRoot, { code, syncFiles = true } = {}) {
  const docs = path.join(repoRoot, 'docs');
  await fs.mkdir(path.join(docs, 'assets'), { recursive: true });
  await fs.writeFile(path.join(docs, 'assets', 'courseware.css'), await loadCoursewareCss(), 'utf8');
  await fs.rm(path.join(docs, 'assets', 'hub.css'), { force: true }).catch(() => {}); // old generated stylesheet
  await fs.writeFile(path.join(docs, '.nojekyll'), '', 'utf8');

  const all = await listCourses(repoRoot);
  const { hasProfile, profile } = await getProfile(repoRoot);
  const targets = code ? [{ code: assertCourseCode(code) }] : all;
  const built = [];
  const generated = ['docs/assets/courseware.css', 'docs/.nojekyll'];

  for (const c of targets) {
    const ccode = c.code;
    let copied;
    if (syncFiles) {
      const pub = await publishCourse(repoRoot, ccode, { dryRun: false });
      copied = pub.copied || [];
    } else {
      // Lecture-wise / partial publish: build the hub page from files already in docs/.
      const existing = await publishedCourseFiles(repoRoot, ccode);
      const quality = await scanQuality(repoRoot, ccode);
      const { lectures } = await getCourseDetail(repoRoot, ccode);
      copied = existing.filter(item => {
        const key = lectureKeyFromFilename(path.basename(item.dest));
        const selected = lectures.find(l => l.id === key?.id);
        return !releaseReview(quality, lectures, selected).blockers.length;
      });
    }
    const html = await buildCoursePage(repoRoot, ccode, copied, hasProfile ? profile : null);
    const slug = ccode.toLowerCase();
    const dir = path.join(docs, 'courses', slug);
    await fs.mkdir(dir, { recursive: true });
    const relPage = `docs/courses/${slug}/index.html`;
    await fs.writeFile(path.join(dir, 'index.html'), html, 'utf8');
    generated.push(relPage);

    // Copy the syllabus markdown alongside the course hub (source of truth copy)
    const sylAbs = path.join(repoRoot, 'syllabi', `${ccode}.md`);
    try {
      await fs.access(sylAbs);
      await fs.copyFile(sylAbs, path.join(dir, 'syllabus.md'));
      generated.push(`docs/courses/${slug}/syllabus.md`);
    } catch { /* no syllabus file */ }

    for (const m of copied) generated.push(m.dest);
    try { await ensureCourseFolder(repoRoot, ccode); } catch { /* link published/ folder */ }
    built.push({
      code: ccode, slug, title: (all.find((x) => x.code === ccode)?.title) || ccode,
      page: relPage, materials: copied.length,
    });
  }

  // Homepage: CV-driven instructor page when a CV profile exists; otherwise the
  // courseware landing. Never overwrite a custom index.html (e.g. portfolio repo).
  let landingWritten = false;
  let homepageWritten = false;
  let homepageSource = 'courseware';
  const landingPath = path.join(docs, 'index.html');
  let existing = '';
  try { existing = await fs.readFile(landingPath, 'utf8'); } catch { /* missing */ }
  const isCustom = Boolean(existing.trim()) && !existing.includes(LANDING_MARKER) && !existing.includes(HOMEPAGE_MARKER);

  if (isCustom) {
    homepageSource = 'preserved';
  } else if (hasProfile) {
    const cards = await homeCourseCards(repoRoot);
    await fs.writeFile(landingPath, buildHomepageHtml(profile, cards), 'utf8');
    generated.push('docs/index.html');
    homepageWritten = true;
    homepageSource = 'cv';
  } else {
    const courses = all.map((c) => ({ code: c.code, title: c.title, slug: c.code.toLowerCase(), hasSyllabus: c.hasSyllabus }));
    await fs.writeFile(landingPath, buildLandingPage(courses), 'utf8');
    generated.push('docs/index.html');
    landingWritten = true;
  }

  return {
    ok: true,
    courseCode: code ? String(code).toUpperCase() : null,
    generated: [...new Set(generated)],
    landingWritten,
    homepageWritten,
    homepageSource,
    courses: built,
  };
}
