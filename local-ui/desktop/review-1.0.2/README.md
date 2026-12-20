# AcadEng 1.0.2 · Instructor experience review

## What changed in a teaching day

| Instructor task | Problem found | Change and expected result |
|---|---|---|
| Start a course | A new draft showed repeated warnings and offered source uploads without a course destination. | The draft goes directly to syllabus input. The source drop area appears when a course is selected and names its destination. |
| Prepare a new term | Electron does not support the browser prompt used for cloning. Hyphenated term codes also lost their lecture target. | Clone opens a validated form that explains which files carry over. Commands preserve codes such as CS502-B. |
| Set lecture dates | Four consecutive prompts required numeric weekday codes. Export was buried in schedule editing. | Export calendar on the saved structure opens one form with weekday buttons, date, time and duration. No redraft is required. |
| Find today's lecture | Long lecture titles were truncated and the instructor had to scan units. | Search by number, unit, title or subtopic. The checklist identifies missing materials. The Materials step checks for both slides and notes across scheduled lectures. |
| Build a lecture pack | Clearing selections could still start a planning job. Existing files could be selected for rebuilding without a visible warning. | Build requires at least one material. A summary lists the selection and identifies existing files that may be replaced. Batch controls stay locked between items. |
| Prepare an explainer | The main workflow had no duration selector. Setup failures were difficult to diagnose. | Choose a target length in Materials, open Voice & Video, then return to Studio with that selection intact. Setup identifies missing dependencies, including FFprobe. Online providers are identified separately from local file storage. |
| Preview and review | A permanent third column compressed the editor. Some preview actions silently did nothing in other views. | Preview opens a large dialog with keyboard dismissal. A script can load as the first artifact. LaTeX actions appear only for TeX sources. |
| Publish | The command palette only opened Studio. A passing score could look like completed publication. | Publish opens the actual review step. The course and lecture actions explain that they prepare local files. GitHub Pages is a separate action. Repeated clicks are disabled while preparing files. |
| Record grades | A browser prompt blocked CSV import in Electron. | A dialog names the file and course, suggests lecture IDs and asks for explicit approval. Replacing an existing record still requires a second confirmation. |
| Use another operating system | Windows and Linux reserved Mac window-control space, showed Mac shortcuts and hid the menu. | The inset is Mac-specific. Windows and Linux expose the menu. The View menu includes zoom and Settings. File actions use neutral wording. |

## Review captures

These are Chromium captures of a temporary course at desktop window sizes. Platform settings were simulated. The test fixture combines a sample course with a separate schedule to exercise missing-material states. No live student records are shown.

[Materials at 1040 pixels](ae-win32start.png) · [Calendar in dark mode](ae-win32calendar.png) · [Voice setup](ae-darwinvoice.png) · [Local publishing](ae-linuxpublish.png)

## Verification and limits

The production UI was exercised at 1040, 1280 and 1440 pixels. The checks covered duplicate clone codes, calendar downloads, lecture filtering, returning from voice settings, command navigation, opening and cancelling grade import, preview dismissal, theme switching and navigation to Library, Research and a new draft. These paths showed no document-level horizontal overflow. The test used a preconfigured workspace and skipped tool installation.

The server and desktop regression suite passed 153 tests. A successful API test does not establish that a native file picker, installer or screen reader behaves correctly. The review did not publish a course externally, approve real grades, test paid AI services or run a full semester build.

## Remaining field checks

- Run first installation and upgrade with a standard user on Windows and Linux. Check system scaling, file pickers, PDF previews and calendar integration.
- Test the teaching workflow with VoiceOver, NVDA and Orca. Keyboard navigation alone does not establish assistive technology compatibility.
- Ask instructors to prepare a lecture and identify which materials students will receive without guidance. Record time to first preview and any confusion about local preparation versus online publication.
- Test long builds through suspend, app closure and network interruption. In-session navigation preserves the materials editor. It does not guarantee that unsaved choices survive a restart.

## Desktop release checks

- Both Mac builds loaded the sample course, opened Find actions and Settings through the native menu, and passed signature checks after quitting. The Intel build ran under Rosetta. Desktop builds now keep the Next.js route cache in memory to avoid modifying signed app files.
- Both Debian packages were unpacked in disposable Linux containers. Their packaged Studio and voice settings endpoints returned HTTP 200. The ARM64 AppImage extracted and its core files matched the Debian package. Both AppImage archives passed integrity checks. The x64 AppImage launcher could not run under emulation.
- The Windows installer passed archive testing. The unpacked app includes the same Studio build and desktop scripts as the Mac and Linux builds. Native Windows and Linux graphical sessions remain unverified.
- These are local builds. Mac signing is ad hoc with no notarization. Windows has no publisher signature. The checksum list is in the desktop dist folder.
