# AcadEng desktop research and video plan

## 1. Stop clipped text before spending more render time

The course CLI sends authored scenes to visuals.manim_scene. Its render preamble refreshes the geometry guard. A translation alone cannot fit a label wider than the safe rectangle. Another risk is a title introduced with add and held with wait before the first correction. Beat scenes use a separate kit. Inspect both paths. Preserve aspect ratio, fit both dimensions before translation, keep the diagram centre stable, and check settled positions after movement. At authoring time wrap at word boundaries or divide dense explanations across beats. Reserve the bottom band for captions. Check wide math, multiline labels, long terminology, transitions, moving cameras and RTL samples. Compare stills with captions enabled at low and final resolutions. [Manim geometry reference](https://docs.manim.community/en/stable/reference/manim.mobject.mobject.Mobject.html)

## 2. Prototype speed without sacrificing comprehension

Use the existing anatomy_auto approach. Show an intact mechanism, isolate a part, animate one causal change, trace its consequence and ask the viewer to predict the next state. Keep part names and colors stable. Test on a queue, an electrical circuit and a labeled cross-section. Compare student predictions, delayed recall and caption readability alongside render time.

| Candidate | Benefit | Cost and decision |
|---|---|---|
| Current Manim, FFmpeg and cached anatomy figures | Existing narration timing, deterministic poses, equations, reusable clips | First choice. Iterate on a single section in preview quality. Reuse unchanged section inputs, invalidate on layout, font, dimensions or renderer changes. |
| [Motion Canvas](https://motioncanvas.io/docs/) | Voice-synced vector diagrams with live preview | Prototype an editable diagram template. Measure startup and export versus the existing browser figure renderer before adding a second editor. |
| [WebCodecs](https://developer.mozilla.org/en-US/docs/Web/API/WebCodecs_API/Video_processing_concepts) with [Mediabunny](https://github.com/Vanilagy/mediabunny) | Encode frames directly in a worker and mux browser output | Probe codec availability and measure hardware acceleration per OS. Keep FFmpeg fallback. Compare frame drops, memory and audio sync. |
| [Blender glTF](https://docs.blender.org/manual/en/3.0/addons/import_export/scene_gltf2.html) | Reuse named meshes, exploded views and cutaways | Reserve for spatial lessons. Record license and attribution per asset. Preload meshes before animation. |

Benchmark the same 60-second narration three times cold and warm per platform, including CPU-only. Log time to first preview, seconds per finished minute, peak memory, text overflow, audio drift and failed sections. Separate voice and model latency. Require no clipped labels and accurate narration before selecting a faster default. No speedup is assumed.

## 3. Research workflow

1. Frame the question, date bounds, eligibility and sources. Offer a rapid scan, scoping map or systematic protocol. For intervention comparisons use PICO where appropriate. Preserve exact queries, dates, filters and per-source counts using [PRISMA-S](https://www.prisma-statement.org/prisma-search). [PRISMA](https://www.prisma-statement.org/) guides reporting. Follow domain methods for conduct.
2. Search a relevant specialist index alongside [OpenAlex](https://help.openalex.org/api/), check recent preprints separately, trace references and citing works, and record unavailable sources. Deduplicate by DOI then review near matches. Link reports of one study. Keep human full-text decisions and exclusion reasons following [Cochrane chapter 4](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-04). Optional [ASReview](https://github.com/asreview/asreview/) prioritization must never silently exclude unseen records.
3. Build an evidence matrix with stable identifiers, design, sample, outcomes, limitations, contradicting findings and appraisal. Check [Crossref updates](https://www.crossref.org/blog/retraction-watch-retractions-now-in-the-crossref-api). A missing abstract or unavailable paper is unknown evidence.
4. Rank candidate gaps by importance, supporting and conflicting evidence, recency and feasibility. Search specifically for work that would refute each gap. Show the nearest competing studies, date checked and remaining uncertainty. A researcher chooses the question.
5. Draft from the selected question and verified evidence. Distinguish proposals from completed studies. Require real data and analyses for empirical results. Audit every claim against source locations and leave unresolved claims flagged. Preserve prior drafts and export editable text and references.

First deliver guided runner tasks, explicit inputs and review checkpoints. Later evaluate a native screening queue with two independent reviewers, conflict resolution, RIS/BibTeX import and versioned project storage. Test zero results, unavailable search, duplicate identifiers, retractions, conflicting studies, changed topic and missing results.
