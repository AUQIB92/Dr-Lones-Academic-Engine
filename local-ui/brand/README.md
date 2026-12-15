# Acadexa — Brand Kit

**Tagline:** *The Intelligence Behind Great Teaching.*

**Descriptor:** Local-first academic studio

**Source logo:** `Logo.png` (original supplied artwork — do not edit)

---

## 1. Brand at a glance

Acadexa is the quiet intelligence behind a great course. It is a local-first desktop studio for university instructors that turns a syllabus into a complete, quality-gated teaching set — slides, notes, assignments, labs, exam-practice sets, explainer videos and a publishable course hub — using the instructor's own AI runners on their own machine.

**Brand story**

Great teaching has always run on preparation that nobody sees: the reading, the structure, the examples, the checks. Acadexa sits beside the instructor as that hidden layer of craft. It turns a syllabus into a course that is already structured, cited, assessed and ready to publish — privately, locally, and under the instructor's own name.

**Positioning line**

> The local-first academic studio that turns one syllabus into a complete, quality-gated course.

**Name meaning**

*Acadexa* joins **academy** with the idea of an **index / nexus** — a place where academic knowledge is gathered, structured and made ready to teach. The name should always be written **Acadexa** (capital A, lowercase rest), never "AcadeXa" or "Acadexa™" in running text.

---

## 2. Logo system

The Acadexa mark is a sculpted teal **A** enclosing an open book with a flame — scholarship, teaching and the spark of understanding in one form.

| File | Use |
|---|---|
| `Logo.png` | Original supplied master artwork (2048 × 2048, warm paper background) |
| `assets/logo-stacked.png` | Transparent full stacked logo (mark + wordmark) |
| `assets/logo-mark.png` | Transparent mark only — app surfaces, watermarks, small placements |
| `assets/logo-wordmark.png` | Transparent wordmark only — dark text on light grounds |
| `assets/logo-wordmark-light.png` | Transparent wordmark in Warm Paper — for dark grounds |
| `assets/logo-horizontal-light.png` | Horizontal lockup + tagline for light/paper grounds (transparent) |
| `assets/logo-horizontal-dark.png` | Horizontal lockup for deep-teal/dark grounds (transparent; mark sits on a Warm Paper tile) |
| `assets/logo-stacked-tagline-light.png` | Stacked logo + tagline on light/transparent grounds |
| `assets/logo-stacked-tagline-dark.png` | Stacked logo + tagline on Deep Teal `#082A35` |
| `assets/app-icon-1024.png` + `app-icon-512/256/128.png` | macOS/Windows desktop app icon: warm-paper tile with the mark |
| `assets/favicon.svg` + `favicon-16/32/64/128/256/512.png` | Browser favicon set |
| `assets/og-image.png` | 1200 × 630 Open Graph / GitHub Pages social card |

### Clear space

Keep **0.5× the height of the A mark** clear on all sides of any logo lockup. Never crowd the mark against edges, text or other elements.

### Minimum sizes

| Asset | Minimum |
|---|---|
| Full stacked logo | 120 px wide / 28 mm print |
| Horizontal lockup | 180 px wide (tagline may be omitted below 240 px) |
| Mark only | 28 px high (simplified favicon from 32 px) |
| App icon | 128 px; use `app-icon-1024.png` for dock/installer |

### Backgrounds

- **Preferred:** Warm Paper `#F6F5F1`, `#FCFBF8` or white.
- **Dark:** use `logo-horizontal-dark.png` / `logo-stacked-tagline-dark.png`, or place the full-color mark on a Warm Paper rounded plate. Do not place the dark-teal mark directly on Deep Teal without a paper plate.
- **Photography:** place the logo on a clean paper or deep-teal panel; never directly over busy imagery.

### Logo do / don't

**Do**
- Use the supplied artwork or transparent exports without alteration.
- Keep the tagline sentence case with its final period: *The Intelligence Behind Great Teaching.*
- Give the mark quiet space and keep it subordinate to the instructor's own name on generated course material.

**Don't**
- Recolor, outline, add gradients, bevels, drop shadows beyond the supplied app-icon art, or stretch/skew the logo.
- Re-type the wordmark in another typeface or re-space the letters.
- Rotate the mark, place it inside unrelated badges, or use it as a pattern on its own.
- Use the full stacked logo where only the mark is legible (e.g. 16 px favicon).

---

## 3. Color palette

All values are also available as CSS variables in `tokens.css` and as JSON in `tokens.json`.

### Core teal — trust, depth, scholarship

| Token | Hex | Role |
|---|---|---|
| Teal 950 | `#06212B` | Deepest surface / footer |
| Teal 900 | `#082A35` | Dark hero / dark-mode canvas |
| Teal 800 | `#0D3C4B` | Primary brand ink, headings, logo wordmark |
| Teal 700 | `#125362` | Secondary headings / strong text |
| Teal 600 | `#177686` | Interactive text / links on paper |
| Teal 500 | `#1E929A` | Primary accent / active controls |
| Teal 400 | `#54AFAF` | Supporting accent |
| Teal 300 | `#69C4BB` | Aqua highlight |
| Teal 200 | `#A6D8D4` | Muted text and borders on dark |
| Teal 100 | `#D9ECE9` | Tinted panels / selected rows |

### Flame gold — insight, warmth, achievement

| Token | Hex | Role |
|---|---|---|
| Gold 600 | `#C98B2E` | Warm accent text on paper |
| Gold 500 | `#DFAF53` | Decorative accent / dividers |
| Gold 400 | `#EAAB39` | Flame highlight / focus accent |
| Gold 100 | `#FBF1D9` | Subtle warm wash |

### Warm paper — the default canvas

| Token | Hex | Role |
|---|---|---|
| Paper 50 | `#FCFBF8` | Elevated card / highlight |
| Paper 100 | `#F6F5F1` | Default app/page canvas |
| Paper 200 | `#EBE8DE` | Secondary surface / disabled |
| Paper 300 | `#D8D4C8` | Borders / dividers on paper |

### Ink neutral — body text

| Token | Hex | Role |
|---|---|---|
| Ink 900 | `#1B2B30` | Body text on light when more neutral contrast is needed |
| Ink 700 | `#33484F` | Secondary body |
| Ink 600 | `#4E6268` | Muted body / captions |
| Ink 500 | `#64777C` | Placeholder / tertiary text |

### Semantic

| Role | Hex |
|---|---|
| Success | `#2E8B6E` |
| Warning | `#C98B2E` |
| Danger | `#B64B3E` |
| Info | `#1E929A` |

**Accessibility:** Deep Teal `#0D3C4B` on Warm Paper `#F6F5F1` and Warm Paper on Deep Teal both pass WCAG AA/AAA for normal text. Gold `#EAAB39` and Teal 300 `#69C4BB` are accent colors — use them for icons, rules, highlights and large graphics, not small body copy on paper.

---

## 4. Typography

| Role | Family | Weight | Notes |
|---|---|---|---|
| Wordmark / display | **Avenir Next** (macOS) → fallback **Manrope / Inter** | 600–700 | Geometric humanist sans matching the custom Acadexa wordmark; tracking −0.02em |
| UI & body | **SF Pro Text** / `-apple-system` / **Inter** | 400–600 | Clean native-desktop legibility at 12–16px |
| Editorial accent | **New York** → `Iowan Old Style` / Georgia | 500–600 | Optional: long-form page titles, pull quotes, course-hub editorial moments |

**Type scale**

- Display: `clamp(2.5rem, 5vw, 4.25rem)`
- H1: `2rem` · H2: `1.5rem` · H3: `1.125rem`
- Body: `0.9375rem` (15px) · Small: `0.8125rem` · Caption: `0.75rem`
- Line height: headings `1.05–1.2`, body `1.6–1.7`

**Tagline treatment:** sentence case, medium/semibold weight, subtle positive tracking (`+0.008em`), always with the period.

---

## 5. Layout & components

- **Canvas:** Warm Paper `#F6F5F1` with soft radial light and a barely-there grain; cards `#FFFFFF` or Paper 50 with `--ax-border` and `--ax-shadow-card`.
- **Radii:** 8px small controls · 12px buttons/inputs · 18px cards · 24px feature panels · pill for chips.
- **Spacing rhythm:** 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64 px.
- **Buttons:** primary = Teal 800→Teal 900 gradient or solid Teal 800 with warm-paper text; secondary = paper surface with border; text links = Teal 600/700.
- **Focus:** `0 0 0 3px rgba(30, 146, 154, 0.28)`.
- **Motion:** calm, `cubic-bezier(0.22, 1, 0.36, 1)`, 150–240ms; no bounce or flash.
- **Dark mode:** Deep Teal 900/950 canvas, Paper 100 text, Teal 300 accents, Gold 400 sparing highlight. Logo uses the dark lockup or paper-plate mark.

---

## 6. Voice & messaging

**Voice:** scholarly, calm, exact, quietly confident. Speaks to faculty as peers — never hype, never "revolutionary AI", never edtech jargon.

**Do**
- Lead with the instructor's craft and ownership: *your course, your materials, your machine*.
- Use concrete academic language: syllabus, lectures, notes, quality gate, course hub.
- Keep promises specific: local-first, one active course free, answer keys never published.

**Don't**
- Say "AI-powered content factory", "revolutionize education", "10x your teaching".
- Overuse exclamation marks or emoji in product surfaces.
- Use student-facing or corporate-L&D language.

**Signature lines**
- *The Intelligence Behind Great Teaching.*
- Local-first academic studio.
- From syllabus to published course — quietly, on your machine.

---

## 7. Usage in product surfaces

- **App shell / splash:** app icon tile (`assets/app-icon-1024.png`) + wordmark `Acadexa` + tagline.
- **Course hubs & published pages:** instructor name and photo remain primary; Acadexa appears as a quiet footer mark: *Built with Acadexa*.
- **Generated materials:** instructor identity is the author; Acadexa is not watermarked onto student PDFs unless the instructor opts in.
- **Favicon / browser tab:** `assets/favicon.svg` + page title `Acadexa — Local-first academic studio`.
