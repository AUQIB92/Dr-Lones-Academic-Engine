import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';

/**
 * Instructor CV → structured profile → courseware homepage.
 * Deterministic extraction (works offline, no AI needed) from PDF/DOCX/MD/TXT
 * text: name, role, affiliation, about, experience, education, research,
 * publications, awards & contact links. Saved to Courseware/profile.json; the
 * CV itself is copied to docs/CV/ so the homepage links it for download.
 *
 * Handles both line-oriented CVs and flattened PDF text (where two-column
 * layouts join "role + dates" or "institution + location" onto one line).
 */

const SECTION_ALIASES = {
  about: ['about', 'about me', 'profile', 'summary', 'professional summary', 'objective', 'biography', 'overview', 'personal profile'],
  experience: ['experience', 'work experience', 'professional experience', 'academic experience', 'employment', 'employment history', 'appointments', 'positions', 'professional appointments', 'academic appointments', 'work history'],
  education: ['education', 'academic background', 'academic qualifications', 'qualifications', 'degrees', 'educational background'],
  research: ['research interests', 'research areas', 'research interest', 'research', 'interests', 'areas of interest', 'research focus', 'specializations', 'specialisations'],
  publications: ['publications', 'selected publications', 'papers', 'journals', 'conference papers', 'research & writing', 'research and writing', 'papers & publications', 'articles'],
  awards: ['awards', 'honors', 'honours', 'achievements', 'awards & honors', 'awards & honours', 'honors & awards', 'honours & awards', 'grants', 'fellowships'],
  skills: ['skills', 'technical skills', 'expertise', 'competencies', 'technical expertise', 'tools'],
  teaching: ['teaching', 'teaching experience', 'courses', 'courses taught', 'teaching & courses', 'teaching experience & courses'],
  service: ['service', 'professional service', 'reviewing', 'leadership', 'activities', 'memberships', 'professional memberships'],
  contact: ['contact', 'contact information', 'references'],
};

const ALIAS_TO_KEY = new Map();
for (const [key, aliases] of Object.entries(SECTION_ALIASES)) for (const a of aliases) ALIAS_TO_KEY.set(a, key);

const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
const EMAIL_GLOBAL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const URL_RE = /(?:https?:\/\/)?(?:www\.)?(?:github\.com\/[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)?|linkedin\.com\/in\/[A-Za-z0-9_.%-]+|scholar\.google\.[a-z.]+\/citations\?[A-Za-z0-9_=&.%-]+|orcid\.org\/[0-9Xx-]+|[A-Za-z0-9-]+\.(?:edu|ac\.in|com|org|io|dev|net|ai)(?:\/[A-Za-z0-9_./?=&%-]*)?)/g;
const SOCIAL_URL_RE = /(?:https?:\/\/)?(?:www\.)?(?:github\.com\/[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)?|linkedin\.com\/in\/[A-Za-z0-9_.%-]+|scholar\.google\.[a-z.]+\/citations\?[A-Za-z0-9_=&.%-]+|orcid\.org\/[0-9Xx-]+)/g;
const DATE_RANGE_RE = /((?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s*)?(?:19|20)\d{2})\s*(?:[–—-]|to)\s*(Present|Current|Now|(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s*)?(?:19|20)\d{2})/i;
const SINGLE_YEAR_RE = /\b(?:19|20)\d{2}\b/;
const ROLE_HINT_RE = /(professor|lecturer|researcher|scientist|faculty|instructor|teacher|dean|head|engineer|scholar|fellow|assistant|associate|consultant|manager|developer|analyst|intern|specialist)/i;
const DEGREE_HINT_RE = /(ph\.?\s?d|m\.?\s?tech|b\.?\s?tech|master|bachelor|mba|msc|bsc|m\.?s\.?|b\.?s\.?|doctorate|diploma)/i;
const INSTITUTION_RE = /(college|university|institute|school|academy|department|centre|center|laboratory|labs?)/i;

function isBullet(line) {
  return /^[\s]*[-*]\s+/.test(line) || /^[\s]*[•·▪◦‣]\s*/.test(line);
}

function clean(s) {
  return String(s || '')
    .replace(/^#+\s*/, '')
    .replace(/^[\s]*[•·▪◦‣]\s*/, '')
    .replace(/^[\s]*[-*]\s+/, '')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/__(.+?)__/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    // PDF font-glyph artefacts (rank symbols etc. exported as Greek/Armenian letters)
    .replace(/[\u0370-\u03FF\u0530-\u058F]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

/** Trim to a sentence/word boundary so descriptions never end mid-word. */
function trimText(s, max) {
  const t = String(s || '').trim();
  if (t.length <= max) return t;
  const cut = t.slice(0, max);
  const lastDot = cut.lastIndexOf('. ');
  if (lastDot > max * 0.5) return cut.slice(0, lastDot + 1);
  const lastComma = cut.lastIndexOf(', ');
  if (lastComma > max * 0.6) return `${cut.slice(0, lastComma)}…`;
  return `${cut.replace(/\s+\S*$/, '')}…`;
}

function headingKey(line) {
  const t = clean(line).replace(/[:：]+$/, '').trim();
  if (!t || t.length > 48) return null;
  const lower = t.toLowerCase();
  if (ALIAS_TO_KEY.has(lower)) return ALIAS_TO_KEY.get(lower);
  // Allow a leading numbering like "2. Experience" or "III. Education"
  const noNum = lower.replace(/^(?:[0-9]+|[ivx]+)[.)]\s*/, '');
  if (ALIAS_TO_KEY.has(noNum)) return ALIAS_TO_KEY.get(noNum);
  // A line that is only the section name followed by " (something)" e.g. "Experience (Academic)"
  const stripped = noNum.replace(/\s*\([^)]*\)\s*$/, '').trim();
  if (ALIAS_TO_KEY.has(stripped)) return ALIAS_TO_KEY.get(stripped);
  return null;
}

/** Title-case ALL-CAPS CV headings while keeping known acronyms/degrees. */
function smartTitle(raw) {
  let t = clean(raw);
  const letters = t.replace(/[^A-Za-z]/g, '');
  if (!letters) return t;
  const caps = (letters.match(/[A-Z]/g) || []).length;
  if (caps / letters.length < 0.75) return t;

  const locks = [];
  const lock = (re, value) => {
    t = t.replace(re, () => { locks.push(value); return `\u0000${locks.length - 1}\u0000`; });
  };
  t = t.toLowerCase();
  lock(/\bph\.?\s?d\b/g, 'PhD');
  lock(/\bm\.?\s?tech\b/g, 'M.Tech');
  lock(/\bb\.?\s?tech\b/g, 'B.Tech');
  lock(/\bm\.?\s?sc\b/g, 'MSc');
  lock(/\bb\.?\s?sc\b/g, 'BSc');
  lock(/\bsql\b/g, 'SQL');
  lock(/\bdbms\b/g, 'DBMS');
  lock(/\biot\b/g, 'IoT');

  const small = new Set(['a', 'an', 'and', 'as', 'at', 'but', 'by', 'for', 'from', 'in', 'into', 'of', 'on', 'or', 'the', 'to', 'with', 'via']);
  t = t.replace(/\b[a-z][a-z0-9]*\b/g, (w, offset, str) => {
    const isFirst = !str.slice(0, offset).trim();
    if (!isFirst && small.has(w)) return w;
    return w.charAt(0).toUpperCase() + w.slice(1);
  });
  t = t.replace(/\u0000(\d+)\u0000/g, (_, i) => locks[Number(i)]);
  return t.replace(/\s+/g, ' ').trim();
}

/** Fix PDF-joined text like "KashmirGanderbal" / "TechnologyHazratbal". */
function unglue(s) {
  return clean(s)
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/\)([A-Z])/g, ') $1')
    .replace(/([A-Za-z])\(/g, '$1 (')
    .replace(/\s+([,.;:])/g, '$1');
}

/** Split "GCET Kashmir Ganderbal, Kashmir, India" → org "GCET Kashmir" + location. */
function splitOrg(raw) {
  const s = unglue(raw);
  if (!s) return { org: '', location: '' };
  const firstComma = s.indexOf(',');
  if (firstComma > 0) {
    const head = s.slice(0, firstComma).trim();
    const tail = s.slice(firstComma + 1).trim();
    const words = head.split(/\s+/).filter(Boolean);
    const CITY_PREFIX = new Set(['New', 'Old', 'North', 'South', 'East', 'West', 'St', 'Saint', 'Mount', 'Port', 'San', 'Los', 'Las', 'El', 'Abu', 'Sri']);
    if (words.length >= 3 && CITY_PREFIX.has(words[words.length - 2])) {
      const city = words.slice(-2).join(' ');
      const org = words.slice(0, -2).join(' ').trim();
      if (org.length >= 2) return { org, location: `${city}, ${tail}` };
    }
    if (words.length >= 2 && /^[A-Z][a-z]/.test(words[words.length - 1])) {
      const city = words[words.length - 1];
      const org = words.slice(0, -1).join(' ').trim();
      if (org.length >= 2) return { org, location: `${city}, ${tail}` };
    }
  }
  return { org: s, location: '' };
}

function cleanUrl(raw) {
  let href = String(raw || '').replace(/[.,;:)\]]+$/, '').trim();
  if (!href) return '';
  if (!/^https?:\/\//i.test(href)) href = `https://${href}`;
  return href;
}

function linkLabel(url) {
  const u = url.toLowerCase();
  if (u.includes('github.com')) return 'GitHub';
  if (u.includes('linkedin.com')) return 'LinkedIn';
  if (u.includes('scholar.google')) return 'Google Scholar';
  if (u.includes('orcid.org')) return 'ORCID';
  return 'Website';
}

function extractLinks(text, email) {
  const out = [];
  const seen = new Set();
  const masked = String(text || '').replace(EMAIL_GLOBAL_RE, ' ');
  for (const m of masked.matchAll(URL_RE)) {
    const href = cleanUrl(m[0]);
    if (!href || (email && href.includes(email))) continue;
    // Skip bare email-provider paths like gmail.com/xyz
    if (/(gmail|outlook|yahoo|hotmail)\./i.test(href)) continue;
    const key = href.toLowerCase().replace(/\/+$/, '');
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ label: linkLabel(href), href });
    if (out.length >= 8) break;
  }
  return out;
}

/** Parse one timeline section (experience / education), flattened or line-based. */
function parseTimeline(lines) {
  const L = (lines || []).map((l) => l.trim()).filter(Boolean);
  if (!L.length) return [];

  const anchors = [];
  for (let i = 0; i < L.length; i++) {
    if (isBullet(L[i])) continue;
    const m = L[i].match(DATE_RANGE_RE);
    if (m) anchors.push({ idx: i, m });
  }

  // No dates at all — treat as one entry split into head lines + bullets.
  if (!anchors.length) {
    const plain = L.filter((l) => !isBullet(l)).map(clean).filter(Boolean);
    const body = L.filter((l) => isBullet(l)).map(clean).filter(Boolean);
    if (!plain.length && !body.length) return [];
    const pre = plain.slice(0, 2);
    const { title, orgRaw } = pickTitleAndOrg(pre);
    const { org, location } = splitOrg(orgRaw);
    const extra = plain.slice(2);
    return [{
      period: '',
      title: smartTitle(title.slice(0, 160)),
      org: org.slice(0, 160),
      location: location.slice(0, 120),
      text: trimText([...extra, ...body].join(' ').replace(/([A-Za-z])-\s+([a-z])/g, '$1$2'), 700),
    }].filter((e) => e.title || e.org || e.text);
  }

  // Lines immediately preceding each date anchor belong to that entry (org/role).
  const preFor = new Map();
  for (let k = 0; k < anchors.length; k++) {
    const a = anchors[k];
    const lowerBound = k === 0 ? 0 : anchors[k - 1].idx + 1;
    const pre = [];
    for (let j = a.idx - 1; j >= lowerBound; j--) {
      if (isBullet(L[j])) break;
      pre.unshift(L[j]);
    }
    preFor.set(a.idx, pre);
  }

  const entries = [];
  for (let k = 0; k < anchors.length; k++) {
    const a = anchors[k];
    const nextIdx = k + 1 < anchors.length ? anchors[k + 1].idx : L.length;
    const preNext = k + 1 < anchors.length ? (preFor.get(anchors[k + 1].idx) || []) : [];
    const line = L[a.idx];
    const dateMatch = a.m;
    const period = dateMatch[0].replace(/\s+/g, ' ').trim();
    const before = clean(line.slice(0, dateMatch.index)).replace(/^[\s|,;:–—-]+|[\s|,;:–—-]+$/g, '').trim();
    const after = clean(line.slice(dateMatch.index + dateMatch[0].length)).replace(/^[\s|,;:–—-]+|[\s|,;:–—-]+$/g, '').trim();
    const inlineTitle = [before, after].filter(Boolean).join(' ').trim();
    const pre = preFor.get(a.idx) || [];

    let title = '';
    let orgRaw = '';
    if (inlineTitle) {
      title = inlineTitle;
      orgRaw = pre.length ? pre[pre.length - 1] : '';
    } else {
      const picked = pickTitleAndOrg(pre);
      title = picked.title;
      orgRaw = picked.orgRaw;
    }

    const stop = Math.max(a.idx + 1, nextIdx - preNext.length);
    const body = [];
    for (let j = a.idx + 1; j < stop; j++) {
      const txt = clean(L[j]);
      if (txt) body.push(txt);
    }
    const { org, location } = splitOrg(orgRaw);
    const text = trimText(body.join(' ').replace(/([A-Za-z])-\s+([a-z])/g, '$1$2').replace(/\s+/g, ' ').trim(), 700);
    entries.push({
      period,
      title: smartTitle(title.slice(0, 160)),
      org: org.slice(0, 160),
      location: location.slice(0, 120),
      text,
    });
  }
  return entries.filter((e) => e.title || e.org || e.text);
}

function pickTitleAndOrg(pre) {
  if (!pre.length) return { title: '', orgRaw: '' };
  if (pre.length === 1) return { title: pre[0], orgRaw: '' };
  // Prefer the line that looks like a role/degree as the title.
  let titleLine = pre[0];
  for (const ln of pre) {
    if (ROLE_HINT_RE.test(ln) || DEGREE_HINT_RE.test(ln)) { titleLine = ln; break; }
  }
  const orgLine = pre.find((ln) => ln !== titleLine) || pre[pre.length - 1];
  return { title: titleLine, orgRaw: orgLine };
}

function parsePublications(lines) {
  const rawItems = [];
  let cur = null;
  const isYearOnly = (s) => /^(?:19|20)\d{2}$/.test(s);
  for (const raw of lines || []) {
    const line = raw.trim();
    if (!line) continue;
    const text = clean(line);
    if (!text || headingKey(line)) continue;
    if (isBullet(line)) { cur = { year: '', text }; rawItems.push(cur); continue; }
    if (isYearOnly(text)) { cur = { year: text, text: '' }; rawItems.push(cur); continue; }
    if (/^(?:19|20)\d{2}\b/.test(text)) {
      const yr = text.slice(0, 4);
      const rest = text.slice(4).replace(/^[\s.:)–—-]+/, '');
      if (rest.length > 8) { cur = { year: yr, text: rest }; rawItems.push(cur); continue; }
    }
    if (!cur) { cur = { year: '', text }; rawItems.push(cur); }
    else if (!cur.text) cur.text = text;
    else cur.text = `${cur.text} ${text}`;
  }
  return rawItems.map((it) => {
    let title = it.text.replace(/\s+/g, ' ').trim();
    let venue = '';
    const vm = title.match(/^(.*?),\s*\((.*)\)\s*$/);
    if (vm && vm[1].trim().length > 10 && vm[2].trim().length <= 180) { title = vm[1].replace(/[,;]\s*$/, '').trim(); venue = vm[2].trim(); }
    let year = it.year || (title.match(SINGLE_YEAR_RE)?.[0] || '');
    if (year) title = title.replace(new RegExp(`^\\[?\\s*${year}\\s*[\\].):–—-]?\\s*`), '').trim();
    year = year || (title.match(SINGLE_YEAR_RE)?.[0] || '');
    return { year, title, venue };
  }).filter((p) => p.title.length > 8).slice(0, 24);
}

function parseAwards(lines) {
  const out = [];
  let last = null;
  for (const raw of lines || []) {
    const line = raw.trim();
    if (!line) continue;
    let text = clean(line)
      .replace(/^((?:19|20)\d{2})(?=[A-Za-z])/, '$1 ')
      .replace(/^((?:19|20)\d{2})(?=[A-Z])/, '$1 ')
      .replace(/,in\s+/g, ', in ')
      .replace(/([a-z])(\d)/g, '$1 $2')
      .replace(/([a-z])([A-Z])/g, '$1 $2');
    if (!text) continue;
    if (/^(?:19|20)\d{2}\b/.test(text)) {
      const year = text.slice(0, 4);
      const title = text.slice(4).replace(/^[\s.:)–—-]+/, '').trim();
      last = { year, title };
      out.push(last);
    } else if (last && !last.title) {
      last.title = text.slice(0, 180);
    } else if (last && /[A-Za-z]{3}/.test(text)) {
      last.title = `${last.title} ${text}`.slice(0, 220);
    }
  }
  return out.filter((a) => a.year && a.title.length > 2).slice(0, 10);
}

function parseList(lines) {
  const out = [];
  for (const raw of lines || []) {
    const cleaned = clean(raw);
    if (!cleaned) continue;
    for (const part of cleaned.split(/\s*[,;•|·]\s*|\s{2,}/)) {
      const p = part.replace(/^(?:research\s+)?interests?\s*[:\-]\s*/i, '').trim();
      if (p.length >= 3 && p.length <= 90 && !out.some((x) => x.toLowerCase() === p.toLowerCase())) out.push(p);
    }
  }
  return out.slice(0, 14);
}

function splitSections(lines) {
  const header = [];
  const sections = {};
  let current = null;
  let inPublications = false;
  const stopKeys = new Set(['education', 'experience', 'publications', 'awards', 'skills', 'teaching', 'service', 'contact', 'about', 'research']);
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) { if (current) sections[current].push(''); continue; }
    if (/CURRICULUM VITAE\s*\d*$/i.test(line) || /^page\s+\d+\b/i.test(line)) continue;
    const key = headingKey(line);
    if (key) {
      current = key;
      if (!sections[key]) sections[key] = [];
      inPublications = key === 'publications';
      continue;
    }
    // A publications entry can accidentally look like a section heading only if
    // it is short; guard against new section names swallowing publications.
    if (inPublications && line.length <= 48) {
      const low = clean(line).toLowerCase().replace(/[:：]+$/, '');
      if (stopKeys.has(low) && current !== low) {
        current = low;
        if (!sections[current]) sections[current] = [];
        inPublications = false;
        continue;
      }
    }
    if (current) sections[current].push(line); else header.push(line);
  }
  return { header, sections };
}

/** Parse raw CV text into the profile structure used by the homepage template. */
export function parseCvText(text, filename = '') {
  const lines = String(text || '').replace(/\r\n?/g, '\n').split('\n');
  const { header, sections } = splitSections(lines);
  const fullText = lines.join('\n');

  const emailMatch = fullText.match(EMAIL_RE);
  const email = emailMatch ? emailMatch[0] : '';

  // Contact links: prefer header + contact block; add social profiles from anywhere.
  const contactText = [...header, ...(sections.contact || [])].join('\n');
  const links = extractLinks(contactText, email);
  const seenLinks = new Set(links.map((l) => l.href.toLowerCase()));
  for (const m of String(fullText).replace(EMAIL_GLOBAL_RE, ' ').matchAll(SOCIAL_URL_RE)) {
    const href = cleanUrl(m[0]);
    if (!href || seenLinks.has(href.toLowerCase())) continue;
    if (/(gmail|outlook|yahoo|hotmail)\./i.test(href)) continue;
    seenLinks.add(href.toLowerCase());
    links.push({ label: linkLabel(href), href });
  }

  // --- header block: name, headline, quote ---------------------------------
  const headerLines = header.map((l) => clean(l)).filter(Boolean);
  const isContactLine = (s) => EMAIL_RE.test(s) || /^https?:\/\//i.test(s) || /(github\.com|linkedin\.com|scholar\.google)/i.test(s);
  const isAddressLine = (s) => /\b\d{5,6}\b/.test(s) || /(jammu|kashmir|india|address|street|road|pin\s*code|postal)/i.test(s) && s.split(/\s+/).length <= 10;
  const isQuoteLine = (s) => /^["“'‘]/.test(s) && /["”'’]$/.test(s);
  const notName = (s) => /curriculum vitae|^resume$|^cv$/i.test(s) || s.length > 80 || /email|phone|mobile|address/i.test(s) || isContactLine(s) || isAddressLine(s) || isQuoteLine(s) || s.includes('·');

  let name = '';
  let nameIdx = -1;
  for (let i = 0; i < Math.min(headerLines.length, 5); i++) {
    const cand = unglue(headerLines[i]);
    if (cand && !notName(cand)) { name = cand; nameIdx = i; break; }
  }
  if (!name) {
    const fromFile = path.basename(String(filename || 'Instructor')).replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()).trim();
    name = fromFile || 'Instructor';
  }

  const headerRest = headerLines.filter((_, i) => i !== nameIdx);
  const quoteLine = headerRest.find(isQuoteLine) || '';
  const quote = quoteLine ? quoteLine.replace(/^["“'‘]+|["”'’]+$/g, '').trim() : '';
  const headlineRaw = headerRest.find((l) => !isContactLine(l) && !isAddressLine(l) && !isQuoteLine(l) && l !== name && (l.includes('·') || ROLE_HINT_RE.test(l)) && l.length <= 140) || '';
  const headline = headlineRaw ? smartTitle(headlineRaw) : '';
  const headerRoleLine = headerRest.find((l) => ROLE_HINT_RE.test(l) && l !== headlineRaw && !isAddressLine(l) && l.length <= 140) || '';
  const headerAffLine = headerRest.find((l) => INSTITUTION_RE.test(l) && l !== headerRoleLine && l !== headlineRaw && !isAddressLine(l) && l.length <= 160) || '';

  // --- structured sections --------------------------------------------------
  const rawExperience = parseTimeline(sections.experience || []);
  const experience = rawExperience.map((e) => ({
    period: e.period,
    role: e.title,
    org: e.org,
    location: e.location,
    text: e.text,
  }));
  const rawEducation = parseTimeline(sections.education || []);
  const education = rawEducation.map((e) => ({
    period: e.period,
    degree: e.title,
    institution: e.org,
    location: e.location,
    text: e.text,
  }));
  const publications = parsePublications(sections.publications || []);
  const awards = parseAwards(sections.awards || []);
  let interests = parseList([...(sections.research || []), ...(sections.interests || [])]);
  const skills = parseList(sections.skills || []);

  // --- role / affiliation: prefer current appointment, then header lines ---
  const current = experience.find((e) => /present|current|now/i.test(e.period)) || experience[0] || null;
  let role = (current && current.role) || smartTitle(headerRoleLine) || '';
  let affiliation = (current && current.org) || headerAffLine || '';
  let location = (current && current.location) || '';
  if (!affiliation && education.length) {
    affiliation = education[0].institution || '';
    location = education[0].location || '';
  }
  if (role && !affiliation) {
    const atSplit = role.match(/^(.+?)\s+(?:at|,)\s+(.+)$/i);
    if (atSplit && INSTITUTION_RE.test(atSplit[2])) { role = atSplit[1].trim(); affiliation = atSplit[2].trim(); }
  }
  // If the headline itself carried the role and there is still no role, use it.
  if (!role && headline) role = headline;

  // Derive research interests from the headline when the CV has no research section.
  if (!interests.length && headline) {
    interests = headline.split(/\s*[·|•]\s*/)
      .map((s) => s.replace(/\b(researcher|professor|specialist|expert|consultant)\b/gi, '').trim())
      .filter((s) => s.length >= 3)
      .slice(0, 6);
  }

  const aboutLines = (sections.about || []).map(clean).filter(Boolean);
  let about = aboutLines.join(' ').slice(0, 900).trim();
  if (!about) {
    const article = role ? (/^[aeiou]/i.test(role) ? 'an' : 'a') : '';
    const fallbackBits = [
      role && affiliation ? `${name} is ${article} ${role} at ${affiliation}.` : role ? `${name} — ${role}.` : '',
      !interests.length && headline ? `${headline}.` : '',
      interests.length ? `Research interests include ${interests.slice(0, 4).join(', ')}.` : '',
    ];
    about = fallbackBits.filter(Boolean).join(' ') || `${name} teaches and publishes course materials here.`;
  }

  const tagline = headline || (interests.length ? interests.slice(0, 4).join(' · ') : about.split(/(?<=[.!?])\s/)[0]).slice(0, 190);
  const highlights = (interests.length ? interests.slice(0, 3) : headline.split(/\s*[·|•]\s*/).filter(Boolean).slice(0, 3));

  return {
    name, role, affiliation, location, headline, tagline, about, quote,
    email, links,
    interests, skills,
    experience, education, publications, awards,
    highlights,
    cv: null,
    generatedAt: new Date().toISOString(),
  };
}

/* ------------------------------------------------------------------ */
/* Storage                                                             */
/* ------------------------------------------------------------------ */

const PROFILE_REL = path.join('Courseware', 'profile.json');

function profileAbs(repoRoot) { return path.join(repoRoot, PROFILE_REL); }

function cleanField(v, max = 180) {
  return String(v == null ? '' : v).replace(/[\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, max);
}

function splitRole(role) {
  const raw = cleanField(role, 180);
  const m = raw.match(/^(.*?)\s*\(([^()]+)\)\s*$/);
  if (m) return { position: m[1].trim(), department: m[2].trim() };
  return { position: raw, department: '' };
}

/** Normalized instructor metadata used by the UI, prompts and hub. */
export function normalizeInstructor(profile) {
  if (!profile || typeof profile !== 'object') return null;
  const split = splitRole(profile.role || profile.position || '');
  const interests = Array.isArray(profile.interests) ? profile.interests.filter(Boolean) : [];
  const websiteLink = Array.isArray(profile.links)
    ? profile.links.find((l) => l && /^website$/i.test(String(l.label || '')))?.href
    : '';
  return {
    name: cleanField(profile.name, 140),
    position: cleanField(profile.position || split.position, 140),
    department: cleanField(profile.department || split.department, 160),
    affiliation: cleanField(profile.affiliation, 180),
    domain: cleanField(profile.domain || (interests.length ? interests.join(', ') : profile.headline || ''), 200),
    email: cleanField(profile.email, 180),
    location: cleanField(profile.location, 160),
    website: cleanField(profile.website || websiteLink || '', 240),
  };
}

/** Sync read used by the job/dispatch prompt builder. */
export function getInstructorDetailsSync(repoRoot) {
  try {
    const profile = JSON.parse(fsSync.readFileSync(profileAbs(repoRoot), 'utf8'));
    const details = normalizeInstructor(profile);
    return details && details.name ? details : null;
  } catch { return null; }
}

export async function getProfile(repoRoot) {
  try {
    const profile = JSON.parse(await fs.readFile(profileAbs(repoRoot), 'utf8'));
    return { hasProfile: true, profile, instructor: normalizeInstructor(profile) };
  } catch {
    return { hasProfile: false, profile: null, instructor: null };
  }
}

function texEscape(value) {
  return String(value == null ? '' : value)
    .replace(/\\/g, '\\textbackslash{}')
    .replace(/([&%$#_{}])/g, '\\$1')
    .replace(/~/g, '\\textasciitilde{}')
    .replace(/\^/g, '\\textasciicircum{}');
}

async function collectTexFiles(dir, out = []) {
  let entries = [];
  try { entries = await fs.readdir(dir, { withFileTypes: true }); } catch { return out; }
  for (const e of entries) {
    const abs = path.join(dir, e.name);
    if (e.isDirectory()) await collectTexFiles(abs, out);
    else if (e.isFile() && e.name.toLowerCase().endsWith('.tex')) out.push(abs);
  }
  return out;
}

/**
 * Safely refresh \author / \institute metadata in existing generated .tex
 * materials (never touches source `.tex` outside the course material folders).
 */
export async function applyInstructorToMaterials(repoRoot, instructor) {
  if (!instructor?.name) return { updated: 0, files: [] };
  const name = texEscape(instructor.name);
  const detailParts = [instructor.position, instructor.department, instructor.affiliation]
    .map((x) => cleanField(x, 160)).filter(Boolean).map(texEscape);
  const detailLine = detailParts.join(' $\\cdot$ ');
  const emailLine = instructor.email ? texEscape(instructor.email) : '';
  const LB = '\\\\'; // LaTeX line break (two backslashes)
  const beamerInstitute = [
    detailLine,
    emailLine ? `[1pt]\\small ${emailLine}` : '',
  ].filter(Boolean).join(LB);
  const articleDetails = detailLine
    ? `${LB}[2pt]\\small ${detailLine}${emailLine ? `${LB}[1pt]\\scriptsize ${emailLine}` : ''}`
    : '';
  const articleAuthor = `${name}${articleDetails}`;

  const dirs = ['Slides', 'Notes', 'Assignments', 'Labs', 'CompetitiveExam', 'InstructorHandouts'];
  const files = [];
  for (const d of dirs) await collectTexFiles(path.join(repoRoot, d), files);
  const updated = [];
  for (const abs of files.slice(0, 600)) {
    let src;
    try { src = await fs.readFile(abs, 'utf8'); } catch { continue; }
    const authorMatch = src.match(/\\author\{([^{}]*)\}/);
    if (!authorMatch) continue;
    const beamer = /\\documentclass(?:\[[^\]]*\])?\{beamer\}/.test(src);
    const privateMaterial = /instructor use only/i.test(authorMatch[1]) || /-(solutions|answer-key)(?:\.|$)/i.test(path.basename(abs));
    const authorValue = privateMaterial
      ? (beamer ? `${name} --- Instructor Use Only` : `${name} --- Instructor Use Only${articleDetails}`)
      : (beamer ? name : articleAuthor);
    let next = src.replace(/\\author\{([^{}]*)\}/, () => `\\author{${authorValue}}`);
    if (beamer && beamerInstitute) {
      if (/\\institute\{/.test(next)) next = next.replace(/\\institute\{[^{}]*\}/, () => `\\institute{${beamerInstitute}}`);
      else next = next.replace(/(\\author\{[^{}]*\}\n?)/, (m) => `${m}\\institute{${beamerInstitute}}\n`);
    }
    if (next !== src) {
      await fs.writeFile(abs, next, 'utf8');
      updated.push(path.relative(repoRoot, abs).split(path.sep).join('/'));
    }
  }
  return { updated: updated.length, files: updated };
}

/** Save the instructor's own details from Settings → Instructor. */
export async function saveInstructorDetails(repoRoot, input = {}) {
  const { HttpError } = await import('./security.js');
  let existing = {};
  try { existing = JSON.parse(await fs.readFile(profileAbs(repoRoot), 'utf8')); } catch { /* first-time profile */ }

  const pick = (key, alias) => (input[key] !== undefined ? input[key] : input[alias]);
  const name = cleanField(pick('name'), 140);
  if (!name) throw new HttpError(400, 'Your name is required — it appears as the author on generated materials.');
  const email = cleanField(pick('email'), 180);
  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new HttpError(400, 'Enter a valid email address.');
  const position = cleanField(pick('position', 'role'), 140);
  const department = cleanField(input.department, 160);
  const affiliation = cleanField(pick('affiliation', 'institution'), 180);
  const domain = cleanField(input.domain, 200);
  const location = cleanField(input.location, 160);
  let website = cleanField(input.website, 240);
  if (website && !/^https?:\/\//i.test(website)) website = `https://${website}`;
  if (website && !/^https?:\/\/[^\s]+$/i.test(website)) throw new HttpError(400, 'Enter a valid website URL (e.g. https://example.edu).');

  const role = [position, department ? `(${department})` : ''].filter(Boolean).join(' ') || cleanField(existing.role, 160);
  const profile = {
    ...existing,
    name,
    role,
    position,
    department,
    affiliation,
    domain,
    email,
    location,
    website,
  };
  const oldLinks = Array.isArray(existing.links) ? existing.links.filter((l) => l && !/^website$/i.test(String(l.label || '')) && !(website && String(l.href || '') === website)) : [];
  profile.links = website ? [{ label: 'Website', href: website }, ...oldLinks] : oldLinks;
  if (!profile.headline && domain) profile.headline = domain;
  if (!profile.tagline && (domain || profile.headline)) profile.tagline = domain || profile.headline;
  if (!Array.isArray(profile.highlights)) profile.highlights = domain ? domain.split(/[,;·|]/).map((x) => x.trim()).filter(Boolean).slice(0, 3) : [];
  if (!profile.about) {
    const article = position && /^[aeiou]/i.test(position) ? 'an' : 'a';
    profile.about = [
      `${name}${position ? ` is ${article} ${position}` : ''}${department ? ` in ${department}` : ''}${affiliation ? ` at ${affiliation}` : ''}.`,
      domain ? `Domain: ${domain}.` : '',
    ].filter(Boolean).join(' ');
  }
  profile.updatedAt = new Date().toISOString();

  await fs.mkdir(path.join(repoRoot, 'Courseware'), { recursive: true });
  await fs.writeFile(profileAbs(repoRoot), JSON.stringify(profile, null, 2), 'utf8');

  const instructor = normalizeInstructor(profile);
  let homepage = null;
  try {
    const { generateInstructorHomepage } = await import('./hub.js');
    homepage = await generateInstructorHomepage(repoRoot);
  } catch (e) { homepage = { ok: false, error: String(e?.message || e) }; }

  let materials = { updated: 0, files: [] };
  if (input.applyExisting !== false) {
    try { materials = await applyInstructorToMaterials(repoRoot, instructor); } catch { /* metadata refresh is best-effort */ }
  }
  return { ok: true, profile, instructor, homepage, materials };
}

function safeFileName(name) {
  const base = path.basename(String(name || 'cv.pdf')).replace(/[^\w.\- ]+/g, '').trim().replace(/\s+/g, '-');
  return base || 'cv.pdf';
}

/** Save the uploaded CV into docs/CV/, parse it into Courseware/profile.json, and regenerate the homepage. */
export async function saveCv(repoRoot, { filename = 'cv.pdf', mime = '', dataBase64 = '', text = '' } = {}) {
  const { HttpError } = await import('./security.js');
  const cvText = String(text || '').trim();
  if (cvText.length < 20) throw new HttpError(400, 'CV text is empty — upload a text-based PDF, DOCX, MD or TXT file.');

  const dir = path.join(repoRoot, 'docs', 'CV');
  await fs.mkdir(dir, { recursive: true });
  await fs.mkdir(path.join(repoRoot, 'Courseware'), { recursive: true });

  const safe = safeFileName(filename);
  const cvAbs = path.join(dir, safe);
  if (dataBase64) {
    const buf = Buffer.from(String(dataBase64), 'base64');
    if (buf.length > 25 * 1024 * 1024) throw new HttpError(413, 'CV file exceeds the 25 MB limit');
    await fs.writeFile(cvAbs, buf);
  }

  const profile = parseCvText(cvText, filename);
  profile.cv = { filename: safe, url: `CV/${safe}`, uploadedAt: new Date().toISOString() };

  // Keep manually-entered instructor details that the CV did not provide.
  try {
    const prior = JSON.parse(await fs.readFile(profileAbs(repoRoot), 'utf8'));
    for (const k of ['department', 'domain', 'website']) {
      if (!profile[k] && prior[k]) profile[k] = prior[k];
    }
    if (prior.position && !profile.position) profile.position = prior.position;
  } catch { /* first CV upload */ }

  await fs.writeFile(profileAbs(repoRoot), JSON.stringify(profile, null, 2), 'utf8');
  await fs.writeFile(path.join(repoRoot, 'Courseware', 'cv.txt'), cvText, 'utf8');

  // Regenerate the instructor homepage in docs/ from the new profile
  const { generateInstructorHomepage } = await import('./hub.js');
  const homepage = await generateInstructorHomepage(repoRoot);

  return { ok: true, profile, cv: profile.cv, homepage };
}
