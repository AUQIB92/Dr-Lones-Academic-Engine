# Reviewing a lecture in AcadEng 1.0.6

In **Studio → Materials**, choose a scheduled lecture. Set the audience, difficulty and written language in Teaching preferences. These settings guide generation. A difficult question should still use simple language. Select Explainer Video to set the narration language, teaching style, pacing and duration. Course videos use Manim.

Open **Review lecture**.

1. **Clarity.** List abbreviations students already know, separated by commas. Run the checks and open a flagged slide. Review the suggested instruction, request a revision, compare both versions and apply it only if it preserves the technical meaning. Recompile the PDF. These checks look for textual patterns in Beamer frames. They can miss gaps or flag intentional notation.
2. **Material history.** Check which inputs changed. Older files without a baseline show Unknown. After comparing them with the current sources, mark individual files reviewed. Select affected materials, inspect the selection and start the build. Files with unknown history or local edits are excluded from automatic selection for their group. Manual rebuilds can overwrite edits. Back up the course before a large rebuild.
3. **Source checks.** Compare the passage with a local textbook edition. PDF page numbers may differ from printed numbers. Choose Supported, Disputed or Unresolved. Changing the source or edition invalidates its recorded decision. An instructor makes the decision. An extracted citation does not verify the claim.
4. **Captions.** Open video review. Select a cue to pause at its timestamp and check the layout at full and phone widths. Density warnings are estimates. Also inspect the video in the intended player.
5. **Scene correction.** For a chaptered explainer with selectable captions, choose a chapter and describe a visual fix. The configured coding runner receives the chapter cues and request and uses local Manim to generate a replacement clip. Studio re-encodes the assembled video with FFmpeg and copies audio, captions and chapters. Compare the preview with the original before applying. Previous videos are retained in the workspace under `.studio/scenes`. Regenerate the full explainer for narration changes. A future full render can replace a localized visual fix.

In the **lecture preview**, open **Check PowerPoint export**. Compare the editable text preview against the current PDF. For complex figures, download PDF pages as images in PowerPoint. Each PDF page becomes a slide, including overlay steps. These images are not editable text. Supply accessible notes separately. Bulk export remains editable text.

In **Publish**, check **Moodle** or **QTI**. Resolve missing pairs and excluded items or acknowledge a partial download. Only recognized exam sets and numbered questions enter these counts. Review the answer keys and test grading in an LMS sandbox before assigning a quiz. Quiz packages contain instructor data.

## Local requirements

- Poppler provides pdftotext for local excerpts and pdftoppm for image-based PowerPoint. Install these tools on PATH and restart Studio. You can open the original PDF without text extraction.
- Use Voice & Video settings to check Manim and the selected voice. FFmpeg and FFprobe are needed for video inspection and replacement. The coding runner must be configured for scene generation. Connected runners may process submitted material remotely.
- Review records and video backups stay under the workspace's .studio folder. Keep this folder private.
