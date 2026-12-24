# LearnNote Privacy

LearnNote is designed as a local-first video learning assistant. This document
describes the data the current implementation handles and when that data can
leave the computer.

## Local backend and data directory

The desktop app and the Windows and macOS source launchers start a FastAPI
service on `127.0.0.1` by default. The browser workspace,
browser extension, and processing pipeline use that local service. No LearnNote
account or project-operated cloud backend is required for the normal workflow.

Videos, uploads, downloaded media, subtitles, audio, frame images, visual
grids, notes, task metadata, model caches, update installers, exports, and the
embedded browser profile are stored under the configured LearnNote data
directory. The initial directory is based on the installation/runtime
location; the Windows client lets the user move it to another non-system drive.

Data is retained until the user deletes the relevant task, model/cache data, or
the data directory. Backups and copies made by the user are outside LearnNote's
control.

Searching document passages and transcripts runs on the local service without
a model call. Search text travels in the request body. The search feature does
not save a history of queries. Opening a result can record reading activity.

In a completed video's processing history you can inspect the temporary audio
and redundant subtitle cache files that are safe to remove. Nothing is removed
by previewing. After confirmation the service checks the files again. Original
downloads, the normalized video, source transcript, notes and annotations remain.

## API keys

Browser and desktop workspaces share the selected model connection through
their local LearnNote service. On Windows and macOS, keys are stored in the
system credential store with a target scoped to the data directory and API
endpoint. The page receives connection metadata, not the saved key. If secure
storage is unavailable, the UI explicitly reports session-only storage; keys
are not written to a plaintext fallback file. Legacy desktop credentials may
still exist under `LearnNote/model/<provider>` until removed separately.

The key is loaded into the local application process when required and sent
only to its selected API endpoint. Clearing the selected connection removes
that saved connection; explicitly supplied environment-variable configuration
is independent and is not deleted.

LearnNote does not intentionally write saved API keys into task JSON,
diagnostic reports, or export bundles. Source/development deployments that use
environment variables or custom scripts remain the operator's responsibility.

The guided model setup can run an explicit connection test. That test sends
the selected provider, model name, API key, and a fixed short `Reply with OK
only.` message from the local backend to the selected provider. It does not
include a video, transcript, note, question history, or other learning
material. The submitted key and provider response are not written to task
records or support bundles.

## Drafts and generated versions

Unsent assistant text is stored in the current browser's local storage, scoped
to the selected note or global conversation, for up to 30 drafts of at most
1,000 characters each. Successful delivery clears the submitted draft; failed
requests keep it available. Erasing the input clears its draft. Browser site
data cleanup removes these device-local drafts. A draft also remembers its
selected skill so the question reopens with the same scope.

Personal skills store a title, a processing choice and a prompt in the browser's
local storage. You can remove a skill from its editor or clear the site's data.
Importing a Markdown template reads it locally. Sending the edited question
uses the selected skill's ordinary data route. Exporting a template writes the
question and its metadata to a Markdown file. The bundled lesson runs locally.
Saving that example adds a Markdown document to your library.

Before regenerating a note, LearnNote retains an exact local snapshot of the
previous generated text in the task's `summary_versions` directory. These
snapshots can be previewed and downloaded without replacing the current user
edition. They remain with the task's local files and are not uploaded by this
version-history feature.

## Native assistant operations

The optional **核对章节概括** tool first prepares a local preview. Only after the
user explicitly confirms that preview does it send the shown generated claims,
selected original text, coarse source locators and coverage counts to the saved
model endpoint. A loopback gateway may forward this request to another provider.
Each confirmation permits one request, up to 12 claims, 6,000 claim characters,
12,000 source characters and 2,000 output tokens, with a 30-second model timeout.
There is no automatic next batch, retry, repair request or provider fallback.
The amount charged is unknown, and closing the dialog or timing out cannot
withdraw content already sent or guarantee that remote processing/billing stops.

Review previews expire after ten minutes and are held only in backend memory.
Results remain in the current dialog; they do not rewrite generated/source text,
personal editions, claim maps or personal review records. The ordinary local
token-usage log may record request metadata and provider-reported token counts,
but not the preview text or response body. Source/model changes invalidate the
preview or returned result. Exact quotation checks establish attribution only;
the model's supporting/contradicting/insufficient judgment is not fact proof.

The optional bounded note workflow requires an explicit per-workflow sharing choice.
It sends the current requirement, fixed selected source and actual read results to
the selected text model; subsequent decisions may resend those results and incur
provider charges. It does not include prior chat or upload extra session logs.
Local `assistant-runs` records retain the user's requirement and references to the
operation journal, which can include read text, full edit backups and export files.
Deleting a workflow record leaves those separately managed operation copies and
the current note intact. Deleting its source removes related workflow records.
Model connection keys/options are not stored in workflow records.
See [bounded note workflows](docs/native-assistant-runs.md) for exact limits.

The **Operate software** panel can read, edit or export the explicitly selected
saved note and change this browser's reading appearance. It can also inspect one
explicitly selected task or course, request cancellation of one task generation,
or pause/resume future course episode preparation. These controls retain existing
files; resuming course preparation does not start processing. A cancellation
request is recorded separately from worker acknowledgement and completion, and
cancellation cannot be undone. The local forms do not
call a model. Submitting a natural-language request sends that request, the
selected source identifier/revision and, for note tools, current reading appearance to the
selected text-model provider. Saved note text and bounded task/course status are excluded unless the user checks
its per-request sharing option. Planning does not execute the proposed operation;
the user reviews its preview before applying it. This feature sends no additional
session-log upload and provides no shell, credential or installation-file tool.

Operation records are stored locally in `assistant-operations`. They can contain
read text, complete before/after note copies for undo, generated export files,
and bounded task/course status snapshots and control receipts. Task/course status
snapshots omit source URLs, local paths, transcripts and model settings.
They are separate from the original source files. The panel lets the user delete
terminal operation records and their associated undo/export copies; doing so does
not change the current note. Deleting the source task or material also removes
its assistant copies; deleting a course removes its related control records.
Forgetting a control record does not reverse cancellation or course pause. The
task/course manifest retains the latest bounded operation marker for recovery.
An interrupted deletion is checked again before a retained
record can be served; damaged records or disk failures produce an explicit error.
Copies the user downloaded or backed up remain outside this cleanup.

Reading operations and their bounded undo receipts are stored with this browser's
existing appearance preferences. Clearing site data removes that local history.
No notification permission, provider connection or security setting is changed by
the reading tool.

## Browser extension data

The local workspace issues a single-use pairing code after you request it.
The code is valid for two minutes. Only enter it in LearnNote's Chrome or Edge
extension. Each browser profile stores its own credential in trusted extension
storage. The workspace retains a digest and connection metadata for validation
and individual revocation. Pairing expires after 90 days. Moving to another
data directory requires pairing again. You can disconnect one profile under
**Settings → Storage and connections** without erasing stored notes. Pairing
does not grant access to a site's video. See the [pairing guide](docs/BROWSER_PAIRING.md).

The Chrome/Edge extension observes the current tab's video elements, iframe
context, subtitles, and media-related network requests so it can build a local
candidate list. A recovery cache of up to 120 media candidates can be kept in
`chrome.storage.local` for up to 30 minutes and is cleared on tab close,
navigation, or a capture-context reset. The persisted cache excludes Cookie
and Authorization request headers, but can contain media URLs, page/iframe
URLs, Referer/Origin metadata, and a size-limited replayable request body.
That observation stays in the browser extension until a LearnNote action needs
the local backend.

When the user opens or reruns the side-panel preflight, selects a candidate, or
clicks **Send to LearnNote**, the extension can read and send the following to
the local backend:

- page URL, title, limited page text, iframe and active-player metadata;
- browser subtitle cues and media resource URLs;
- selected request/response headers and replay evidence needed to fetch media;
- cookies for the page and candidate media domains, including partitioned
  cookies when the browser exposes them.

Cookies are not sent to a LearnNote-operated cloud service. They are used by
the local downloader to access media that the current browser session can
already access. Persisted task snapshots and diagnostics redact cookie and
authorization values.

For compatibility with `yt-dlp`, LearnNote can create short-lived
`cookies.txt` or `subtitle_cookies.txt` files in the local task directory.
They are deleted in a `finally` cleanup after each media or subtitle download
attempt, including failed attempts. A process crash or forced termination can
still interrupt cleanup, so the task directory should be treated as sensitive.

## Network connections

LearnNote makes network requests only for selected features and normal media
access:

- **Video and subtitle retrieval:** the downloader contacts the page, media
  hosts, CDNs, and supported platform endpoints supplied by the user or
  detected by the extension.
- **Remote transcription:** when an OpenAI-compatible or Groq-style remote ASR
  engine is selected, the extracted audio is uploaded to the configured
  provider. Local `faster-whisper` transcription does not upload audio for
  transcription, although model files may need to be downloaded initially.
- **Text and vision models:** prompts, transcript excerpts, questions, and,
  when visual understanding is enabled, frame-grid images are sent to the
  configured model endpoint. Provider presets include third-party services;
  a custom OpenAI-compatible endpoint can also be configured.
- **Model/tool downloads:** local model files and downloader dependencies may
  be fetched from their upstream distribution services during setup or first
  use.
- **Updates:** the Windows client checks this repository's GitHub Releases
  endpoints. If the user downloads an update, it retrieves the installer and
  published checksum from GitHub and verifies SHA-256 before installation.

Each third-party service applies its own privacy, retention, account, and model
training terms. Users should select providers and settings appropriate for the
sensitivity of their course material.

## Telemetry and crash reports

The current repository does not include a product analytics, advertising,
behavioral tracking, or automatic crash-reporting integration. LearnNote does
not intentionally send task usage statistics to the project maintainer.

Operating systems, browsers, GitHub, video sites, model providers, package
registries, reverse proxies, and custom deployment infrastructure may maintain
their own network or access logs.

## Exports, diagnostics, and sharing

Exports and diagnostic reports are created locally. LearnNote redacts known
cookie, authorization, API-key, request-body, and sensitive query values from
persisted diagnostic surfaces, but users should still review files before
sharing them. Video titles, page domains, transcript text, notes, screenshots,
and timing information may remain because they are part of the learning task.

Do not attach unreviewed task directories or full export bundles to public
issues. Follow the reporting guidance in [SECURITY.md](SECURITY.md).

## Custom server deployments

Docker/server deployments are not equivalent to the default local desktop
boundary. The operator determines who can connect and is responsible for
authentication, HTTPS, storage encryption, retention, backups, logging, and
deletion. A remote deployment can receive the content that users submit through
its web client. Public server mode does not support extension pairing.

## Questions and privacy issues

For a non-sensitive question, open a
[GitHub issue](https://github.com/hurry060215-tech/learnnote-assistant/issues/new).
Do not post credentials, private URLs, personal data, or unredacted diagnostics
publicly. For a possible vulnerability or data exposure, use the private
reporting process described in [SECURITY.md](SECURITY.md).
# 本地 Token 用量记录

客户端在资料目录的 `token-usage.sqlite3` 中记录更新后模型请求的时间、模型名称、服务域名、用途、完成状态、耗时及服务商返回的输入/输出/总 Token 数。记录不包含 API Key、提示词或回答正文。服务商未返回用量时保留缺失值，不估算为零；该记录不是账号余额或账单，也不包含其他应用的使用量。可以在“设置 → Token 用量”查看累计用量和最近 100 次请求。

个人主页的可选称呼保存在当前浏览器的本地存储中，不创建在线账号。主动打开没有本地视频的 B 站笔记来源时，客户端使用 B 站官方外链播放器，浏览器会向该平台发出播放请求。可选语音模型只在用户点击下载或明确使用本地转写时从模型仓库获取；仅阅读字幕不会触发模型下载。


## Optional community perspectives

Comments and danmaku remain off by default, locally stored, and separate from
transcripts, course claims and review evidence. Enabling this lane does not
start a website crawl. Only explicitly supplied samples are stored. Author
labels are omitted. A conservative local filter drops obvious promotion and
player-control text, redacts recognizable email/phone/contact strings, and
collapses duplicate text even when repeated at different playback times.
This is a best-effort filter, not a guarantee that all personal information is
recognized; review samples before saving or sharing them.

Keyword-based groups such as audience questions and possible disagreements
are organizational hints, not factual conclusions. The lane supports removing
one item, clearing a task, and a separate JSON export. Disabling it does not
silently erase previously saved samples. No Bilibili API crawl or authenticated
comment API collection is enabled by this implementation.

For an already-authorized Bilibili video tab, the extension offers an explicit
**Preview visible perspectives** action. It reads supported, fully visible
comment bodies or danmaku in the current viewport, including supported open
shadow roots. It does not scroll, load more, read author profiles, request site
permissions, or fall back to whole-page text. The limits are 20 items, 2,000
characters per item, 20,000 characters total, and 1,500 visited nodes. Unknown,
partially clipped, hidden or unsupported content is skipped. Synthetic fixtures
do not establish compatibility with every current live page layout.

The action sends that bounded text only to the displayed loopback service for
existing local sanitization. No model is called. Raw input is not put in task
files, diagnostic logs, extension storage or the preview cache. Sanitized
previews are memory-only and initially unchecked. Preview tokens are usable
for five minutes; expired entries are pruned on later preview/save activity,
and bounded memory is cleared when the service exits. Closing/cancelling clears
the extension preview; it does not promise immediate server-memory erasure.

A separate **Save selected perspectives** action persists only the selected
reviewed text to the existing community store. The task, tab, video and Bilibili
part must still match. Saved source URLs retain only the canonical video path
and validated `p` part, never tracking or authentication query values. Missing
source timestamps stay unknown. Navigation, revocation or source changes
invalidate pending browser previews. Cancelling after Save was dispatched may
not undo a completed local write; inspect saved items and use existing Delete
if needed. Neither collection nor saving includes community text in model
requests, transcript evidence, course claims or ordinary Q&A citations.

## Optional questions using selected community perspectives

The community dialog can separately preview a question using explicitly selected
saved perspectives and bounded excerpts from a completed task's owned original
transcript. This remains off until community perspectives are enabled; enabling
or saving perspectives never grants model-sharing consent. Every question needs
a fresh unchecked approval of the displayed question, exact text, and saved
model endpoint. Generated notes, page context, browser credentials and ordinary
assistant history are excluded from that payload.

The preview is local and makes no model request. Approval is single-use, kept
only in bounded process memory for up to five minutes, and bound to the actual
shown text, task/source, selected records and model connection. A new preview
supersedes the prior one for that task. Closing discards the browser review; it
does not promise immediate erasure of an unused server token. Deleted or changed
selected records, disable/clear, changed task/source/model/credentials or data
roots invalidate dispatch or acceptance. Existing stream cancellation stops
local waiting but cannot recall transmitted data or prevent remote charges.

This optional mode only uses the cancellable streaming route; the ordinary
nonstream route rejects selected-opinion fields without consuming approval.
A single logical answer can involve the existing stream-options compatibility
retry. Both attempts are revalidated, with SDK retries remaining disabled under
the existing streaming policy. Ordinary QA retry behavior is unchanged. Costs
are unknown. The entire opinion-assisted answer is unverified, released only after
scope revalidation, and stays in the current dialog. It never enters ordinary
QA/global history, assistant runs/operations, source evidence, notes, claims,
study records or normal exports. Existing token-usage metadata may still be
recorded, without prompts or answers. Saved perspective exports remain separate.
Manual entries with no source URL are labelled as having unverified origin.
A saved matching source URL does not establish how an older entry was collected.

## Local activation checklist and support summary

LearnNote keeps a bounded local checklist for 30 days: service started,
extension connected, first task started/succeeded, coarse error categories,
and application version. It records no learning content, URL, title, task ID,
key or unique device identifier. There is no remote analytics or support
sender. Settings → Storage and diagnostics lets you turn recording off,
delete and disable it, preview each export field, cancel, or save exactly the
reviewed JSON locally. Sharing that file is a separate manual choice. Deleted
facts do not repopulate until recording is explicitly enabled again.
See [the data dictionary and retention controls](docs/LOCAL_SUPPORT_DATA_DICTIONARY.md).
