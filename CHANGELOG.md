# Changelog

All notable changes to LearnNote are documented here. The project follows semantic versioning while the `0.x` series is under active development.

## 0.2.26 - Reading and source review

- Search original passages and timed subtitles across the library and return from the exact highlighted source. Preserve title search, personal edits and in-note find.
- Keep review status outside generated prose. Respect paired quotes and questions, locate relevant section cues without upgrading their verification, and preserve supported speech-recognition variants.
- Answer workspace and pairing questions locally. Include the parent topic when looking up a nested section.
- Pair each Chrome or Edge profile explicitly. Update the desktop client and extension together. Accept timecodes in the clip controls.
- Make offline HTML responsive and keep navigation inside the preview. Use pypdf 7.2.0 and render scanned pages with PDFium in an isolated worker.
- Improve large-caption indexing, catalog transactions, terminal diagnostics and opt-in cleanup of reproducible intermediates.
- Build one shared Windows media stack with matching sources. Verify upgrade files and release help links against the staged installation.

## 0.2.25 - Paste, find and resume

- Start from pasted Markdown or text and resume by title. Keep the passage in view when switching between search, edits, quotations and personal supplements.
- Retry unavailable bodies and annotations independently. Protect unsent edits and reconcile an identical edition after a lost response.
- Preserve existing source IDs, improve long-document imports, return exact matching excerpts and avoid exposing answers across local practice questions.
- Isolate clip, subtitle and location state across browser videos and parts. Keep public lesson links, playback and readings synchronized.
- Match exports to the chosen saved revision across preview, HTML, Word, PDF and Markdown. Allow the original and personal annotations to be selected independently. Reject stale revisions.
- Clear unsaved keys on service changes, honor explicit account selection and resume update status without applying stale or modified files.

## 0.2.24 - A study workspace with source-linked practice

- Open a bundled lesson with timed subtitles, return from a note to the original moment and practise with local source excerpts.
- Choose a study skill, keep drafts separate by source, and start a new topic without carrying earlier video answers into the next conversation.
- Connect Step Plan with the subscription endpoint and a full model ID, even when model discovery is unavailable.
- Index long transcripts for faster source lookup, retain the visible passage after reflow and distinguish personal edits from original documents.
- Clarify the extension handoff and keep the container health check aligned with its configured port.

## 0.2.23 - Resume reading and reliable handoff

- Resume reading at the last paragraph and retain inputs while configuring a model.
- Show the destination of extension handoffs, improve low-contrast frame OCR, and recover progressive note updates.

## 0.2.22 - Reliable installation, extension pairing and private exports

- Restore missing media on re-upload, preserve concurrent answers, and keep local paths and signed URLs out of sanitized bundles.
- Fix Windows source startup and extension pairing, and reserve browser connections for workspace actions.

## 0.2.21 - Confirm PDF worker exit and retain cleanup

- Confirm macOS worker exit within a bounded grace period when process counters disappear before exit status becomes visible; live uninspectable workers still fail closed.
- Attempt bounded child reaping even when process-group cleanup fails, retaining the original error.
- Retain pypdf 6.21.4 and existing parser limits; preserve stored data and extension component version 0.2.20.
- Pin installed upgrade acceptance to published v0.2.20. Give the local-range acceptance helper file-backed stdin without relaxing its timeout or assertions.

## 0.2.20 - Bound PDF parsing

- Update pypdf to 6.21.4 for the xref trailer loop and shared page-tree resource exhaustion fixes.
- Run PDF text extraction in a bounded child process, including preview and stored-source extraction; keep upload endpoints off the event loop.
- Preserve existing data, password errors, page anchors and extraction limits. OCR remains a separate path.

## 0.2.19 - Preserve edits and isolate recovery failures

- Protect notes and annotations entered while asynchronous navigation is pending, retaining selection and history when leaving is declined.
- Isolate malformed or unreadable task manifests during recovery without rewriting originals or hiding database errors.
- Preserve one next-page request during background refresh and render it after older refreshes settle.
- Accept every reviewed runtime file in the actual extension distribution; reject extra unreviewed files before changing the installed extension.
- Repair macOS preview media-tool prerequisites, canonical path checks and extension asset completeness.
- Use the extension component version for update status, download and installation independently of the client release.
- Retain installed reading, paging and architecture acceptance in all future releases, with an applicable older stable upgrade baseline.

## 0.2.17 - Responsive libraries, reliable recovery and visible reading targets

- Load standalone materials in pages of 100 with full-library title search, preserving focus and loaded pages across refreshes; resolve source links and learning-space members even outside the loaded page.
- Read task summaries once without mutating tasks on listing. Fetch full details on demand and refresh only affected views; late retry responses no longer redirect a user who has moved elsewhere.
- Keep catalog and subtitle manifest reads responsive during another task's index update, while retaining Windows read/replace/delete exclusion and serialized task mutations.
- Publish search, evidence and revision receipts atomically, skipping content reads and reindexing for progress-only updates. Preserve backed-up schema migrations and rebuild missing FTS projections from stored content.
- Recover queues using per-process ownership leases and execution lanes, preserving paused callbacks and preventing orphaned queue heads from starving subsequent tasks.
- Contain Windows media processes in an owned Job before execution and reap the whole process tree on completion, cancellation, timeout and failure.
- Update affected image/PDF parsing, certificate, file-lock and build dependencies to patched releases: Pillow 13.0.0, pypdf 6.21.2, certifi 2026.10.19, filelock 4.2.1 and setuptools 84.1.0; synchronize source installation floors and Windows build pins.
- Browse saved audience opinions beyond the first 500 items with bounded paging; retain filtering, selection and clear boundaries without automatically fetching more comments or sending them to a model.
- Keep outline h2/h3/h4 jump targets below the measured sticky toolbar and utility strip while preserving the existing reading appearance.
- Make opt-in playback follow use the unobscured reading region; leave visible claims in place and handle oversized targets without hiding the start beneath fixed controls.
- Require the immutable 0.2.16 installer and its verified SHA256 for 0.2.16 → 0.2.17 installed upgrade acceptance. Retained 0.2.16 diagnostics continue to use their own 0.2.15 predecessor.
- Release/install boundary: current-source tests and browser screenshots are not installed-package evidence. Same-commit gates, packaging, installed fresh/upgrade acceptance and uploaded-asset verification remain mandatory before publication; existing installations need the corresponding release package.
- Known limits: historical 180-minute synthetic-caption runs exceeded the five-second post-transcript readability gate. Later complete 80-sample passes do not resolve that cross-run variance or establish fixed real-video processing time.
- Real customer-video failures, real-model quality, four-hour real-video acceptance, Word/WPS layout and full platform acceptance remain unproved or incomplete. Windows builds are unsigned without signing credentials; macOS unsigned/unnotarized builds remain previews, and extension-store publication is independent.

## 0.2.16 - Safe diagnostics, subtitle retry and source context

- Preview the exact allowlisted diagnostic bytes before explicit local save; share one report across Markdown, JSON and support archives, without automatic upload or sending. Keep unrecorded historical versions, request totals, usage and cost unknown.
- Preserve saved-transcript text retries and bounded chunk diagnostics; fix narrow literal source-check false positives without treating heuristic matches as fact verification.
- Label raw transcript samples explicitly and expose surrounding context; retain legacy outline artifacts and use genre-neutral summary guidance.
- Repair tablet settings width and wrapped mobile action labels; preserve progressive reader continuity and admitted tasks during stale-list refreshes.
- Retain explicit data-directory migration with stopped-source copy, validation and config-last activation. Existing unsigned macOS arm64 evidence is bounded; snapshot restoration is not newer-schema downgrade or credential transfer.
- Release/install boundary: source changes do not update existing installations. Packaging, installation/upgrade checks and downloaded-asset verification must pass before publication; install the corresponding release to receive these changes.
- Known latency limit: historical 180-minute synthetic-caption runs exceeded the five-second post-transcript readability gate. Later complete 80-sample passes do not establish that this cross-run variance is fixed; its specific cause remains unresolved.
- Known limits: no claim that a particular real-video failure is fixed or that all open issues are complete. Real-model quality, four-hour real-video acceptance, Word/WPS layout and full platform acceptance remain incomplete. Windows unsigned builds and macOS preview/store boundaries remain unchanged.

## 0.2.15 - Progressive drafts, explicit review and clearer reading

- Refine reading hierarchy and responsive controls, preserve sidebar state, and align the public website with the current workspace.
- Add opt-in whole-note and bounded chapter review with version/restore safety; keep AI drafts and reviewed content distinct.
- Stream source-bound text/topic drafts and recoverable visual batches; expose conservative attempt timing and preserve unknown/partial token usage.
- Separate claim candidate retrieval from support evaluation, repair Unicode excerpts and timestamp links, and respect declared vision image limits.
- Preserve personal content across backup/restore failures, stabilize material catalogs, and make task cancellation/retry generation-safe.
- Add reviewed native assistant editing/export tools, resumable local screen-subtitle extraction, and complete filtered graph exports.
- Known limits: real-model quality, four-hour real-video acceptance, Word/WPS layout, Chrome permission/store installation, macOS acceptance and the full issue matrix remain incomplete. Windows builds are unsigned unless signing credentials are configured; macOS unsigned builds remain previews. GitHub publication does not submit extension stores.

## 0.2.14 - Bounded transcription and honest evidence review

- Bound long-audio ASR to five-minute windows with identity-checked atomic checkpoints; recover completed windows instead of requiring an all-at-once allocation.
- Separate heavy/light task budgets, improve cross-process upload leases, cancellation, event replay deduplication and reconnect lifecycle handling.
- Fix the claims HTTP response, improve Chinese candidate retrieval, and downgrade outdated cached verification states without treating candidate matches as verified facts.
- Show AI-draft review notices in the reader and exports; respect the question opt-out and remove duplicate exported titles.
- Repair caption revocation races and compatible Pydantic/Core dependency locks; require commit-bound reliability evidence before release packaging.
- Validate one 38-minute real video with the existing DS configuration; this is not a universal speed or semantic-accuracy benchmark.
- Known limits: native Chrome permission/store installation, Word/WPS layout, macOS acceptance and the broader issue acceptance matrix remain incomplete. Windows builds are unsigned unless release signing credentials are configured.

## 0.2.13 - Evidence, learning-space and browser closeout

- Preserve imported source bytes and decoding metadata; allow an explicit, safe re-decode without replacing the raw input.
- Add versioned claim verification boundaries, source-revision status, progressive artifact status and checkpoint recovery details.
- Add batch learning-space source preview, explicit source refresh, reference-only backup/restore, practice edit/delete, and export presets with local font availability warnings.
- Report partial scanned-PDF OCR coverage instead of presenting processed pages as a complete document.
- Keep assistant citations in the main reader, including cross-source time ranges; do not expand a duplicate excerpt under the answer.
- Tighten Bilibili DOM subtitle fallback to leaf caption nodes and reject settings/menu values such as opacity percentages and translation controls.

## 0.2.12 - Learning spaces, reliable captions and unified exports

- Make ordinary video summaries use a short overview, core points and natural content sections without forcing self-test questions; depth now controls detail only, while explicit practice is opt-in.
- Add independent learning spaces with source references, learning goals, focus, daily review limits, question types, practice preview, and separate materials/practice/review-plan views.
- Migrate legacy course manifests idempotently and keep one shared FSRS card and review history when a card belongs to multiple spaces; unassigned cards appear under existing review.
- Route the assistant by actual intent instead of treating every question as a question about the selected note; hide the permanent Skill selector and make source scope/model/Skill details expandable.
- Locate citations in the main reading area by source ID and time range, restore the previous summary position, and keep playback as an explicit action.
- Add a shared HTML/DOCX/PDF export contract with selectable content and typography, offline HTML preview, tables, links, bold/code runs, images, transcript and practice exports.
- Filter Bilibili subtitle-settings UI from DOM subtitle fallback, background normalization and backend evidence so controls such as opacity and subtitle size cannot become transcript cues.
- Make local launcher scripts honor the ignored `learnnote-config.json`, preventing a configured data directory from being replaced by the repository's empty default data directory.

## 0.2.10 - Captions first and source preview

- Read platform captions independently of local client discovery; skip unrelated Bilibili page frames and coalesce repeated probes.
- Reuse matching player video metadata and player request URLs; cache exact video/part captions in memory and recheck the source before handoff.
- Show query duration or cache state. Put searchable, collapsible original text before generation options and align client/extension visual hierarchy.
- Bundle extension 0.2.10; store distribution is independent. Authenticated live Bilibili latency remains unverified; no seconds-level guarantee is made.
- Stabilize the study activity test clock and update browser acceptance for collapsed subtitle preview.

## 0.2.9 - Clearer reading and reliable updates

- Tighten reading and dialog spacing, increase text contrast, and expose regular, clear and bold text weights with two reading presets.
- Keep settings routes collapsed, make review navigation consistent, group older assistant messages and label their dates.
- Report saved model connections and remote model requirements correctly; recover update checks from GitHub API rate limits using the official release and checksum manifest.

- Repair update buttons and unsaved-settings protection; retain verified download metadata across restart and honor disabled automatic checks.
- Protect nested data folders during rollback, reverify packages before execution, and preserve the active port in all restart paths.
- Expose desktop-owned update actions to the local browser with strict origin checks and single-use intents; server deployments cannot install software.
- Clip selected subtitle ranges once and map remote playback back to the original video offset.
- Treat timestamps as location hints rather than support verification; flag ungrounded quantities and mark legacy claim mappings for review.
- Keep the Google-review extension source and version at 0.2.8. Client, installer and extension versions are independently validated.
- Add real browser update-control and typography checks, plus a Windows rollback test with nested data sentinels.

## 0.2.8 - Reliable summaries and source navigation

- Normalize paraphrased model titles without rejecting otherwise valid summaries; preserve fenced code and later section content.
- Keep transcript drafts distinct from generated summaries, report actual output validation errors, and offer summary-only retries.
- Probe both Bilibili av and BV URLs. Preview and search subtitle paragraphs in the extension with source-bound video seeking.
- Open Bilibili's official player from subtitle-only local notes without downloading video, preserving the selected part and timestamp.
- Add a local personal overview with provider-reported Token totals, recent usage and review entry points; unknown usage stays unknown.
- Make local speech model preparation explicit and optional, recognize existing cached models, and surface download failures.
- Preview FSRS review intervals and preserve submission identity when retrying a failed rating request.

## 0.2.7 - Persistent settings, drafts and recovery

- Share the selected local model connection across browser, desktop and extension tasks without returning API keys to the page.
- Roll back credentials when settings fail to save; remove stale endpoint credentials when clearing or replacing a connection.
- Keep scoped assistant drafts through reload and failures, and make history loading retryable.
- Preserve previous generated notes before retry and expose read-only previews, copy and download.
- Stop explicit AI work before media extraction when the model is not configured; expose sync failures without losing current edits.
- Keep durable queue results, restored content modes and model endpoints consistent.

## 0.2.6 - Streaming assistant and reading layout

- Stream actual provider content for global and source Q&A, with waiting status, stop, timeouts and incomplete-history protection.
- Simplify the assistant start state; retain Skills and context inside optional details.
- Place the persistent video player above the note with pinning and resizable sidebars.
- Make subtitle extraction, text notes and visual notes explicit in creation and extension workflows.
- Use original caption boundaries and nearby passages for retrieval instead of fixed stepped windows.

## 0.2.5 - Captions-first learning preview

- Query platform/player captions before video download in text-only learning; retain requested note style and depth.
- Add Bilibili browser-session caption lookup and bounded backend player-API fallback with exact part selection.
- Distinguish actual AI summaries from transcript fallback, keep errors actionable, and retry summary without repeating extraction.
- Add recorded task timeline and downloadable processing logs, collapsible sidebar, quieter lists and an on-page outline.
- Make generated time-range references navigable, including transcript-only sources.
- Add OpenRouter OAuth PKCE with local callback and bound system credential storage, plus expanded model discovery.
- Refresh the public website and README with documented source/processing boundaries.

## 0.2.4 - Workflow reliability preview

- Reconnect the extension, preserve its active workspace, and use the actual subtitle-only path when clicking Send with full captions.
- Reuse a running desktop instance per data directory; handle startup failures and restart sequencing visibly.
- Keep existing notes during resume; reuse local ASR only when media fingerprint, ASR settings and cached content match.
- Save and preview appearance locally, protect unsaved settings by section, and keep assistant drafts through delayed replies.
- Open settings and source views without reloading the workbench.

## 0.2.3 - Global assistant preview

- Add an explicit application skill catalog, transparent routing and global help/status/search/chat without requiring a selected note or a LearnNote account.
- Preserve source-specific question history with skill metadata, and persist global conversations separately in the local data directory.
- Add backdrop/Escape dismissal, unsaved-edit protection, semantic tool back navigation and workspace history.
- Add pinned notes and list sorting; respect reduced-motion preferences and remove obsolete landing-page style rules.

## 0.2.2 - Product workbench preview

- Restore a visible AI assistant with contextual conversation history, citations, suggestion prompts and saving answers to annotations.
- Restore six settings sections, model discovery/provider controls, transcription, style/template profiles, resource controls and reading preferences.
- Replace the sparse welcome page with source creation, processing presets, runtime status and recent notes; add consistent icons, outline navigation, focus reading and associated versions.
- Add extension style/format overrides, client preference loading and Markdown/SRT result saving while preserving on-demand capture.
- Fix the out-of-scope query reference after task creation and retain legacy model configuration on first use.

## 0.2.1 - Unified workspace preview

- Integrate courses, batch links, cited comparison, review proposals/plans, range learning, OCR, scoped questions, annotation editing and diagnostics into the new workspace.
- Export saved user revisions to Markdown, DOCX and PDF; optionally include personal annotations.
- Add storage inspection, explicitly scoped index backup/restore and cleanup preview.
- Exclude the legacy application shell and assets from desktop packages, enforced by the release-tree audit.
- Add a full browser acceptance flow for the unified tools and support short complete Chinese review facts.

## 0.2.0 - Redesign preview

- Replace the default application shell with an independent reading workspace: one creation dialog, source panel, editable user revisions, annotations and focused review.
- Preserve legacy specialist tools at `/web/classic.html` while moving core interactions off the old app script and layered stylesheets.
- Replace repetitive default fallback templates with explicitly labeled complete transcript extracts. Process long text-model inputs in blocks rather than silently truncating the tail.
- Redesign the public website and README around actual user workflows and stable release links.
- Add optimistic edit-conflict checks, full-source preservation tests and a browser interaction gate for the new workspace.

## 0.1.56 - 2026-09-06

### Added

- Manual courses with ordered sources, bounded public playlist previews, paused batch submission, course-scoped review and citation-based keyword comparison. Shared terms are explicitly not treated as causal or semantic agreement.
- Learning tasks for selected cached-video ranges with relative timeline labels and conservative subtitle reuse. Clip exports now transcode accurately instead of including an earlier keyframe interval.
- Optional local RapidOCR with bounded frame sampling, image-hash cache, bounding boxes, confidence and an unreviewed status; OCR-only frames are kept out of vision-model requests.
- A permanent browser interaction gate for complete document reading, code contrast, review-source access, progress updates and mobile title clearance.

- Durable, bounded local task execution with one heavy worker per data directory, immediate cancellation of queued work, and restart recovery that never persists browser cookies or model keys in the queue.
- Personal annotations stored independently of generated notes, preserved across note versions and same-file reimports, with optional DOCX/PDF exports containing personal additions.
- Complete local-source reading with progressive long-document loading, editable export tables, embedded local keyframes, and release SBOM/resolved-dependency evidence.

### Fixed

- Windows desktop builds include the local faster-whisper runtime and validate native ASR/OCR imports before packaging; model weights remain an on-demand download.

- Cancelled queue Futures no longer execute callbacks or stop subsequent work; stopped queues reject new jobs. Build/signing command failures now stop Windows release packaging.

- FSRS graduation no longer writes a null step into SQLite; new cards use native FSRS initialization, and existing schedules can be rebuilt explicitly from complete review histories after a backup. Study exports no longer inherit the 500-row UI pagination limit.

- Restoring the task index no longer replaces the database containing local materials and canonical evidence.
- Timestamps alone no longer imply verified claims; source matching uses numeric time ranges and preserves existing table-of-contents anchors.
- Code fences, comments, indentation and paragraphs survive normalization, import, reading and export. Long materials are no longer silently limited to 40 anchors or 4,000 characters per anchor.
- Study day boundaries and activity follow an IANA timezone, including DST; paused plans reject reviews and hide due-card actions.
- Review sessions display short extractive source points with visible evidence links, deduplication and live progress, rather than whole-note Markdown answers.
- Video upload limits and disk reserve checks apply before multipart spooling and during writes; failed uploads clean up partial files.
- Extension heartbeat expiry now accommodates the two-minute MV3 heartbeat and a delayed tick.
- Mobile reader headers no longer overlap the top bar; empty libraries have one primary action, model setup is directly discoverable, and code text remains readable in both themes.
- Reliability workflow braces, outdated visual assertions and masked native-command failures were corrected. Visual acceptance now runs on relevant pull requests.

### Release engineering

- GitHub Releases are assembled as resumable drafts, downloaded and checksum-verified before publication. Published assets are never clobbered by reruns.
- Release builds emit a CycloneDX inventory, resolved Python versions and source metadata, and request a pinned GitHub provenance attestation. Hosted signing/store/publication checks remain release-time validations.

### Earlier main-preview additions

- Subtitle-ready progressive drafts, reconnectable SSE progress, per-attempt timing, batched frame extraction, bounded visual concurrency, and task-local visual caches.
- Canonical Unicode decoding and mojibake quarantine for UTF-8, UTF-16, GB18030, Shift-JIS and common legacy text paths.
- Evidence-first note documents, editable Word and print-ready PDF export, first-class local materials, a local study dashboard, and an opt-in community-perspective lane.
- A restrained glass-assisted desktop/mobile design system with four purpose-led mobile destinations, accessible 200% scaling, dark-mode fallbacks, and a simplified first-run path.
- Guided model setup with provider presets, official Key-console shortcuts, model discovery, a real short-chat connection check, secure Windows credential storage, and automatic return to the interrupted learning flow.

### Security

- The private data directory is no longer exposed as static web content; task assets use bounded allowlist routes.
- DOCX, PDF and Notion exports now share secret and signed-URL sanitization.
- Task and material deletion cascade through local evidence, community context and derived review records; index restore performs a white-listed migration with rollback snapshots.
- Study-card creation accepts only canonical local evidence and initializes FSRS state on the server.
- Model connection checks accept only built-in HTTPS provider hosts or loopback endpoints, never persist the submitted Key, and use a fixed prompt without learning material.

## 0.1.55 - 2026-08-23

### Added

- Subtitle-first local study workflow, dynamic bilingual status copy, and evidence-grounded local task outputs are now included in the verified release.

### Fixed

- The browser extension no longer installs invasive page-world hooks for fetch, streams, MediaSource, WebSocket, and player libraries on every page and iframe.
- Media request capture is limited to media and XHR traffic; DOM and Performance collection now uses narrow selectors and incremental resource caching without a periodic fallback scan.
- Late extension recovery injects only the isolated lightweight content collector, preventing video playback and complex pages from stalling after detection starts.
- Page collection is now fully on demand: no script runs inside normal pages until the LearnNote Side Panel is opened, snapshots leave no observers or timers behind, and per-tab network capture expires after five minutes.

## 0.1.53 - 2026-08-06

### Added

- An Obsidian companion plugin can import and resync completed LearnNote tasks, preserve personal additions, and continue evidence-grounded course Q&A from the Obsidian sidebar.
- The desktop client now shows concise release notes after the first launch of an updated version and keeps the current version notes available from Settings.
- Release packaging checks now require an in-app release-note entry matching the client version.

### Fixed

- Release-tree and installed-client smoke tests now fail when bundled release notes are missing, incomplete, or version-mismatched.
- The Obsidian plugin workflow now pins third-party Actions to reviewed commit SHAs, restoring the repository reliability gate.

## 0.1.52 - 2026-08-01

### Fixed

- Media requests from nested course players now retain the iframe's actual Referer, so Chaoxing-style POST playback APIs keep the correct lesson context during extension handoff.
- Visual acceptance now follows the currently visible workspace state and accepts responsive task rows with restored actions instead of stalling on historical tasks or enforcing the obsolete fixed row height.

## 0.1.51 - 2026-07-30

### Fixed

- Result export and advanced-tool popovers now close after selection, on outside clicks, and with Escape instead of remaining over the note.

## 0.1.50 - 2026-07-28

### Fixed

- Republishes the verified 0.1.49 fixes under a new immutable release after the original release page could not accept its already-built assets.

## 0.1.49 - 2026-07-28

### Fixed

- The notes workspace now provides persistent controls for collapsing the navigation rail and notes list, plus a focus-reading mode that hides both panes.
- The advanced actions menu now uses grouped, labeled commands and no longer overflows or stretches the page with hidden task metadata.
- Broad AI assistant summary questions now use transcript windows across the full timeline, while legacy browser recommendations and player-page text are removed from assistant evidence.
- Bilibili transformed-cover detection now uses bounded string parsing instead of an expensive user-controlled regular expression.

## 0.1.48 - 2026-07-28

### Fixed

- New notes no longer embed raw browser-page recommendations, ads, player controls, or comments in the learning context, and existing notes hide the legacy noisy block when displayed.
- The desktop note outline now remains visible and clickable on the right while the document scrolls.

## 0.1.47 - 2026-07-28

### Fixed

- Local transcription now publishes an eight-second heartbeat and processed-audio progress instead of appearing frozen at 52% during long CPU transcriptions.
- LearnNote now keeps Hugging Face, XDG, and Torch model caches inside its configured data directory even when another desktop application defines machine-wide cache variables.

## 0.1.46 - 2026-07-28

### Fixed

- Bilibili DASH video and audio fragments are classified and paired before handoff instead of remaining unconfirmed fragments.
- Playing media can confirm audio from live `captureStream()` tracks and decoded-audio bytes even when the extension attaches after playback has started.
- AVIF and transformed image covers are excluded from media candidates instead of being mistaken for AVI video.
- Weak static media hints can no longer outrank verified same-frame playback resources.

## 0.1.45 - 2026-07-28

### Changed

- Browser captions only replace audio transcription when their timeline coverage is credible; comments, danmaku bursts, and partial visible captions remain fallback evidence.
- Appearance settings now apply consistently across the client with working light/dark themes, four palettes, three text sizes, three density levels, and a live preview.

### Fixed

- Bilibili `audio/mp4` M4S resources are classified as audio instead of generic fragments, while cover images, scripts, styles, and pseudo MIME URLs are excluded from media candidates.
- The settings page no longer overlaps the fixed navigation rail between 681 and 900 pixels.

## 0.1.44 - 2026-07-27

### Changed

- Bilibili and other yt-dlp-first platforms now resolve the page before direct browser media candidates so separate DASH audio and video streams are merged when possible.
- GitHub Actions use the reviewed setup-python 7.0.0, docker/metadata-action 6.2.0, and upload-artifact 7.0.1 releases.

### Fixed

- Provisional browser handoff evidence no longer reports an unconfirmed audio track as definitively missing or blocks note generation.
- Windows media probing explicitly decodes FFmpeg and FFprobe output as UTF-8, preventing complete videos with Chinese filenames from being misreported as missing all tracks and duration.
- Direct browser media candidates remain available when the preferred page resolver cannot acquire the media.
- Opening the browser fallback for a newly created task no longer makes the extension side panel discard the completed handoff when that client tab becomes active.

## 0.1.43 - 2026-07-26

### Changed

- GitHub Release publication now uses the runner's authenticated `gh` CLI, removing the final Node 20 action-runtime warning.
- Container and Pages workflows use the latest reviewed major releases of their pinned Actions; website visual tests use Playwright 1.62.

### Fixed

- Browser media detection no longer promotes Bilibili subtitle and caption endpoints to the primary video resource.
- Pending or confirmation-stage tasks can be abandoned and deleted immediately from the note library instead of becoming stuck in cancellation.
- yt-dlp TLS EOF failures use bounded retry with backoff and report a retryable network error instead of incorrectly claiming that the video server refused the request.
- Browser request context now forwards the real page user agent only when available and otherwise leaves yt-dlp request-header selection intact.

## 0.1.42 - 2026-07-25

### Changed

- GitHub Actions release, Pages, container, dependency-review, and checkout steps use their current Node 24-compatible major versions.
- Release workflows pin third-party Actions to reviewed commit SHAs while retaining their major-version comments for maintenance.
- Dependabot only raises Python and npm version requirements when the existing constraints do not already allow the update.
- Backend minimums now include the FastAPI, Uvicorn, multipart, Requests, and yt-dlp versions exercised by the final release gates.
- Container releases now publish immutable semantic-version tags alongside `latest` and commit-SHA tags.

### Fixed

- Release metadata, website links, browser-extension assets, and installer fallback version now stay aligned; issue templates no longer hard-code a stale example version.

## 0.1.41 - 2026-07-24

### Changed

- Browser handoff now reuses fresh media preflight results and opens the accepted task directly in the desktop client.
- Task polling is adaptive and updates live progress in place instead of rebuilding the task library and media reader.
- Desktop focus requests no longer reload the same task route, preserving video playback and reading position.
- The public container image is available anonymously from GHCR.

### Fixed

- Stable video identity no longer treats title updates, signed URL renewal, or resource-list changes as a different page.
- Retried extension handoffs are idempotent and cannot create duplicate tasks.
- Concurrent send clicks are collapsed into a single handoff request.
- Mobile note reading no longer places the fixed desktop library pane over the video and timeline.

## 0.1.40 - 2026-07-24

### Security

- Media preflight now validates DNS results, pins the checked destination, and revalidates every redirect before connecting.
- Provider detection requires exact host or subdomain boundaries instead of accepting lookalike hostnames.
- Task question fallback responses no longer expose exception details, local paths, or provider credentials.
- Replaced potentially expensive media URL and HLS key regular expressions with bounded linear parsers.
- Strengthened browser object URL validation and security regression tests.

## 0.1.39 - 2026-07-24

### Added

- Apache-2.0 open-source governance and third-party notices.
- Branded application, installer, website, and browser-extension assets.
- Browser-store listing, permission, privacy, and review documentation.
- CodeQL, dependency review, Dependabot, scheduled reliability checks, and protected-branch contribution flow.
- Previous-version upgrade, synthetic long-video, and model-provider contract gates.

### Changed

- Browser extension setup now distinguishes install, reload, and version update actions.
- Windows release signing covers the desktop executable as well as the installer when a certificate is configured.

## 0.1.38 - 2026-07-24

### Added

- Reproducible real teaching-video case on the public website.
- Privacy and security policies.
- Installed-release smoke testing and SHA-256 release checksums.

### Fixed

- Rejected or repaired notes containing unsupported duration, terminology, or example claims.
- Media-export integrity metadata now describes the exported media file.
- Temporary downloader cookie files are cleaned up after success or failure.
- Current Edge extension smoke tests use the current side-panel controls.
