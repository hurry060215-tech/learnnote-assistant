# LearnNote design contract

Status: **one integrated study workspace, December 2026**. LearnNote brings
the lesson, the learner's notes and the original evidence into the same reading
flow. Use a warm paper surface, high-contrast ink, a compact table of contents,
and a single prominent action at each step. The older two local concepts are
historical studies. Screenshots from the running app govern visual review.

Every new page, dialog, navigation item, and component must follow this contract.
Read it before UI work and update it in the same change as an intentional token
change. Prefer the existing component and semantic color variables over adding a
second style system.

## Scope and intent

The main app is `web/index.html` and **only** `web/desk.css`; appearance preferences
come from `web/reading-settings.js`. `web/classic.html`, the public `site/`, and the
browser extension are separate surfaces. Do not load their styles into the main
workspace. Earlier images under `docs/design/` are archived concepts, not current
pixel acceptance baselines.

LearnNote is a quiet local study workspace. Starting a note, reading it, verifying
its source, and adding personal understanding are the primary tasks. Preserve
left-aligned body text, legible hierarchy, useful state transitions, and a balanced
reading column. Symmetry means equal insets and coherent alignment within the
available workspace; it does not mean centering paragraphs or ignoring an open
sidebar.

## Colors

Use the semantic variables below. Hex values are opaque unless alpha is explicit.

| Role / CSS variable | Light | Dark |
| --- | --- | --- |
| Canvas `--bg` | `#FAF9F5` | `#211F1B` |
| Navigation / secondary surface `--panel` | `#F0EDE4` | `#302D26` |
| Opaque reading surface `--paper` | `#FFFEF9` | `#292620` |
| Primary text `--ink` | `#24231F` | `#F4EDE1` |
| Secondary text `--muted` | `#5F5A50` | `#CBC1B1` |
| Divider / control border `--line` | `#D3CDBF` | `#575145` |
| Default accent `--accent` | `#A44127` | `#F0A182` |
| Selection / hover surface `--tint` | `#F4E4D8` | `#473229` |
| Lesson sample `--sage-bg` / `--sage-ink` | `#E4EBDE` / `#344C3A` | `#344335` / `#E4EBDE` |
| Destructive / error text `--danger` | `#A13A2C` | `#FFAAA0` |

A fresh profile starts in clay. Keep saved accents, including graphite on
older profiles. The reader and assistant both use the same appearance adapter.

Supported user accent pairs, light / dark:

| Preference | Light | Dark |
| --- | --- | --- |
| Clay (new profile) | `#A44127` | `#F0A182` |
| Graphite (neutral) | `#303832` | `#D5D9D6` |
| Teal | `#087B83` | `#81D6D5` |
| Blue | `#4057A0` | `#ABBDFF` |
| Plum | `#79516F` | `#D9AED0` |

Use accent for primary actions, selected navigation, focus, and source links.
Primary buttons use `--accent` background and `--bg` text. Do not introduce a new
accent or turn muted text into low-opacity primary text. Existing specialist
colors (`#25897A` timeline completion, `#A05B2A` waiting route text, `#687C65` usage
meter, `#151515` video canvas) are exceptions to audit for contrast, not new palette
tokens to copy. Status must also have text or a shape cue.

## Typography

The brand uses Georgia. Short titles and section headings use the local
Noto Serif SC, Source Han Serif SC, Songti SC, STSong and SimSun stack.
UI and default reading sans share `--ui-font`: `"Noto Sans SC", "Noto Sans CJK SC",
"PingFang SC", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", system-ui,
sans-serif`. Chinese-capable families precede the Latin system fallback. No remote
font download is required. Serif/mono remain explicit reader preferences. Font
rendering can differ by OS; the visual gate records actual platform fonts for
Chinese/mixed body text and UI labels through Edge DevTools. A CSS stack alone
is not proof that those fonts rendered. Do not reuse the website's limited
character subset for arbitrary user notes.

| Role | Size | Weight | Line height |
| --- | --- | --- | --- |
| UI body | 16px | 400 | 1.55 (24.8px) |
| Body paragraph outside reader | 16px inherited | 400 | 1.8 (28.8px) |
| Button / select | 15px | 600 | 1.55 (21.7px) |
| Form label | 14px | 600 | 1.55 (21.7px) |
| Supporting text | 15px | 400 | inherited |
| Compact metadata / eyebrow | 12px | 500 | 1.55 (18.6px) |
| Home title | 32–46px desktop, 25–32px in compact columns | 700 | 1.35 |
| General dialog h2 | 23px | 700 (browser h2 default) | 1.6 |
| Tools dialog h2 / settings section h3 | 20px | 700 | 1.6 |
| Home section h2 | 23px | 700 | 1.35 |
| Reader body | 17px default | 500 default | 1.65 (28.05px) |
| Reader h1 | `clamp(28px, 2.5vw, 38px)` in the default layout | 700 | 1.35 |
| Reader h2 | 22px | 650 | 1.6 (35.2px) |
| Reader h3 | 18px | 650 | 1.6 (28.8px) |
| Reader code | 14px, Consolas / monospace | 400 in blocks | 1.5 in blocks |
| Assistant answer | 15px | 500 | 1.65 (24.75px) |

Reading preferences remain authoritative: sizes 15/16/17/18/20px; weights
400/500/600; line heights 1.65/1.85/2.1; widths 760/940/1120px; sans/serif/mono.
Use `--reader-size`, `--reader-weight`, `--reader-leading`, `--reader-width`, and
`--reader-font`; do not hard-code a new page around the default only.

Title, body, and metadata must be distinct. Do not make all content bold to create
hierarchy. Body paragraphs, forms, note rows, and explanations align left. Center
only short controls or numeric comparisons when their component requires it.

## Spacing and layout

Use this baseline vocabulary when adding spacing. These names describe existing
values; they are not yet CSS custom properties. Do not mass-replace the existing
CSS before the reference review.

| Token | Value | Use |
| --- | --- | --- |
| space-1 | 4px | tightly related controls / metadata |
| space-2 | 8px | compact control groups |
| space-3 | 12px | normal control and field relationships |
| space-4 | 16px | grouped content / narrow surface insets |
| space-5 | 20px | section content |
| space-6 | 24px | surface padding / section separation |
| space-8 | 32px | wide reading inset / dialog padding |
| space-10 | 40px | legacy intermediate reading inset |
| space-12 | 48px | annotation inset on wide screens |
| space-16 | 64px | desktop home offset below toolbar |

Existing optical values such as 7px icon gaps, 9px button block padding, 10px
sidebar gaps, and 14px sidebar insets remain component-specific. Reuse the
component rather than making a new general spacing scale from every literal.

- Sidebar: 232px default, user resizable between 200px and 420px where room
  permits. At <=760px it is a 264px overlay. A closed mobile sidebar has no shadow.
- The library loads standalone documents in pages of 100, with one existing-style
  44px "加载更多资料" action below the list. Title search covers the full catalog;
  total counts include unloaded documents. Unchanged refreshes preserve list focus,
  status disclosures and the number of pages already opened.
- Keep the title filter and its Enter action distinct from original-text search.
  The latter is a local dialog opened by the labeled sidebar button or
  Ctrl/Cmd+Shift+F. Search only on explicit action. Show the matching words,
  their document section or caption time, and offer a return to the same
  result. Keep source titles and excerpts out of persistent search history.
  Narrow layouts put source information and snippets on separate rows.
- Sidebar padding: 22px top, 14px inline, 12px bottom. Footer controls size to their
  content and can wrap; the theme control sits at the trailing edge. Hidden
  controls must not leave fixed empty grid tracks.
- Toolbar: 72px high, 24px inline padding; narrow viewports use a 62px minimum and
  10px inline padding. Workspace container queries allow controls to wrap when a
  panel narrows the main column.
- Home: max-width 960px with a responsive 20–48px inset, 16px on phones.
  Keep URL normalization, file drop and browser handoff together. The action
  below the composer opens a three-minute local lesson for an empty library.
  Pasted text stays in the current window until the learner saves it. Show
  an optional title, the exact body, a save action and a way to clear the draft.
  Never read the clipboard or contact a model on paste. On smaller screens the
  four source and settings actions use two columns. Keep actions at least 44px high.
  With saved materials, show the title and resume action in one row. Exclude
  that entry from the recent list. Record the source only when its body is
  available. A failed open must not replace the previous reading position.
- The sample opens on the relevant frame with sound off until playback. Cue
  boundaries use the new cue at its exact start. Match the bundled teaching
  note before attaching sample timestamps to a saved document.
- Ctrl/Cmd+K and the skill button open the same catalog. Show the source scope
  and the suggested question before a user sends it. Keep drafts per source.
  The floating selection actions never send text by themselves. Reveal quiz
  answers and their evidence only after the reader chooses to see them.
- Reader: max-width 940px by default, centered within the workspace. Wide reading
  inset is 24px block / 32px inline; <=1250px uses 30px; <=760px uses 24px / 18px.
  The workspace container query at <=720px sets 20px inline reading insets.
  Outer reading gutters are 24px, then 16px at <=1250px, then 10px at <=760px.
- Annotation, personal review, and editor widths follow `--reader-width`. Body,
  review summary, and annotation content share the same inline insets at every
  breakpoint. Personal review defaults to a 44px summary plus one concise, visible
  truthfulness boundary. Details and explicit mark/revoke/refresh actions expand
  only on request; navigation resets the disclosure, polling does not.
- Assistant: 430px default; 320–720px user range within available room. Above
  1100px it reserves main-column space; at <=1100px it overlays. At <=760px it is
  full width. At assistant-container widths <=600px, including desktop side panels,
  the header puts the source label on a separate second row. At container widths
  <=360px the header uses one column and actions wrap. At viewport widths <=360px
  the panel can scroll so controls remain reachable at narrow effective zoom.
- Desktop page contents appears only when the width and `data-contents-fit` allow
  it; do not reserve an empty column when hidden.
- General dialog: min(540px, viewport minus 28px), maximum 90dvh, 32px padding;
  24px padding at <=760px. Settings is a larger scrolling workbench with a fixed
  header/footer, not a scaled version of the general form dialog.

Within a surface, related headings, body, fields, and rules should share an edge.
For new pages use equal left/right outer insets. Keep long text readable when both
side panels are open; hide or wrap secondary controls before compressing prose.

## Components: shape, border, and elevation

| Component | Radius | Border | Shadow |
| --- | --- | --- | --- |
| Button / input / select / textarea | 7px | 1px; transparent button default, `--line` field border | none |
| Note navigation row | 7px | none | selected button: inset 2px 0 `--accent` |
| Settings navigation item | 7px | transparent | none; selected `--tint` fill |
| Common status / code / study card | 8px | 1px `--line` where bounded | none |
| Source / source inspector | 10px | 1px `--line` | none; pinned source: 0 8px 24px `#00000011` |
| General dialog / bounded grouped card | 12px | 1px `--line` | dialog: 0 24px 100px `#00000022`; card: none |
| Profile dialog / home source composer | 16px / 18px | 1px `--line` | composer: 0 4px 14px `#35260A08` and 0 1px 2px `#35260A09` |
| Source chip | 999px | 1px `--line` | none |
| Tabs container | 8px | none | active tab: 0 1px 4px `#00000011` |
| Mobile sidebar when open | 0 | trailing 1px `--line` | 20px 0 90px `#00000022` |
| Assistant at <=1250px | 0 | leading 1px `--line` | -20px 0 70px `#172B4020` |
| Reader / annotation surface / recent-note row | 0 | dividers only | none |

Buttons use 9px block / 13px inline padding by default; compact actions reuse
their existing component. Primary hover retains the accent and applies brightness
1.12; secondary hover uses `--tint`. Disabled opacity is 0.55. Keyboard focus is a
2px `--accent` outline, offset 3px. Do not remove focus to improve screenshots.

Use one main action per task area. Keep destructive controls secondary and labeled.
The top reader toolbar keeps editing, source, and assistant access. The utility
strip keeps source state and contents visible, with export, learning tools,
typography, frame index, versions, and focus mode in a native “更多操作” disclosure.
There is one edit entry. The disclosure closes on selection, outside pointer, or
Escape; Escape returns focus, and dialog actions inherit a visible return target.
Outline navigation keeps h2/h3/h4 below the measured toolbar and utility strip,
with a 12px gutter and the existing 140px minimum heading scroll offset.
Reopening the same edition positions the previously visible passage below
the live toolbar and utility strip. Preserve the fraction already read when
the paragraph reflows. A saved position contains no text. In the utility strip,
distinguish the loaded original from the user's saved revision.

Find and personal supplements are beside the outline. In the reading view,
Ctrl/Cmd+F opens an in-memory text search inside the sticky strip. Match across
inline formatting without rewriting the rendered note. Enter, Shift+Enter and
Escape move forward, backward and close. Highlight using the reader palette.
At 195 CSS pixels, place the close control on the input row and keep the
counter and two navigation actions on a second row. The More menu opens
entirely inside the window. Document-specific confirmations clear on a
selection change. If opened from a quote, Escape returns to that button. Retain the reading
position across a detour to write a supplement. Opening the editor on a long
note uses the current result or the visible paragraph. Ctrl/Cmd+S saves an
edit, Ctrl/Cmd+Enter submits a supplement. Returning home always shows the
top of the home page.

Clear the old editing buffer before switching sources. Until the new edition
loads, keep editing and export unavailable. Failures in the body and the
annotation list have independent retry actions. Do not replace an unsubmitted
supplement with an older one silently. A compact assistant yields the screen
to a citation and offers a return to the same answer. Only highlight an
excerpt or word after checking its exact UTF-16 offset against the source.

Keep the assistant transcript separate from saved supplements. Make known
abstentions actionable by offering to revise the question, protecting any
current draft. Ask which parts to keep when a question and answer exceed the
8,000-character annotation limit. Never truncate a saved answer. Use the
standard dialog, display the live count, and keep edited text after a failed
save. Cancel and Escape return to the conversation.

Exports use the explicitly selected, saved edition. Show the original and
revised versions in a selector only when a revision exists. Tell editors that
unsaved typing is excluded. Keep format, inclusion controls, preview and download
visible before the advanced layout controls. An old preview cannot authorize a
silent change of edition. Existing clients without an edition selection keep
their original behavior.

On generated video notes, keep the review status in the structured source
list. Complete sentences, bracketed questions and quotations stay together.
Explicit timestamps remain visible at 16px. Automatically linked passages
are off by default in the AI reader and can be shown in place. An adjacent
timestamp or section topic provides navigation only. Never imply that a
translation, an inference or unreviewed OCR text has been verified. Preserve
the original file revision when reading an older note with automatic hints.

The default workspace export keeps the reading copy free of machine IDs.
Full references require an explicit checkbox and remain available in the
previous format. Never save that choice in a layout preset. The preview
follows section links within its own document. Changes to the edition or
included material invalidate pending previews and downloads. Screen HTML
uses local fonts, at least 17px body text and 16px source, caption and footer
text. Use responsive margins, light and dark paper, keyboard-scrollable tables
and code. A4 print respects the selected type size, margins and orientation.

A finished video's processing record can show a file-specific storage preview.
Display the affected intermediate files and byte counts, what will be retained,
and separate cancellation and confirmation actions. Never reclaim by opening
the panel. A changed task or file invalidates the confirmation.
The assistant's empty explanation and dismissible suggestions share the history
surface. Sending begins a regular history; hidden/dismissed preference state is
preserved. The composer has one 2px focus ring, never competing inner/outer rings.
A new answer starts with its question and opening lines visible. User scrolling
takes precedence over new output. Reopening the same source keeps the visible
answer and the collapsed state of older messages.
For Step Plan, offer the full model ID beside a missing or abbreviated
selection. Correcting the ID is local. Only an explicit test sends a request.
Clear test feedback when the endpoint, credentials or model change. Entered
keys belong to one provider address. Changing that address clears the draft
key with an explanation. A trailing slash leaves the same address intact.
Keep each component's version, progress and actions together in the update
center. List automatic update preferences below them. An offline check or
missing history cannot claim that the installation is current.
The update center reports Windows executable download/apply capability explicitly.
On macOS/Linux, keep official release information and manual-update guidance visible,
disable automatic installer download, and hide executable actions even when a copied
Windows download receipt is ready. Reuse existing status, link, and control styles.
Keep processing details collapsed and visually secondary; warnings stay visible.
Progressive generated chapters keep their prose readable and show one concise
draft boundary. Literal source-matching counts describe wording only, never
fact verification; final publication retains its independent evidence gate.
The secondary “核对章节概括” tool previews one bounded set of generated claims,
the exact selected source text, and the saved model destination. Every request
needs a fresh explicit checkbox and send action, including the next batch.
Show model opinions as supporting, contradicting, or insufficient selected
text, with expandable verbatim quotations. Results are ephemeral and never
rewrite a note or change personal review records. Chapter-review action rows are
centered inside the dialog while body/source text stays left-aligned; a rejected
request shows its no-retry notice once. Reuse tools-dialog styles,
semantic colors, left alignment, and 44px controls; preserve loading, unavailable,
rejected, closed, and stale-request states without automatic requests or retries.
Empty states name the missing content and give a relevant next action; keep them
within the same surface grid. Avoid adding decorative cards around every line.

The source panel keeps the original-page link outside the virtual transcript
scroll area. Supported timestamp links are explicitly labeled; Bilibili's
documented external player is named separately from the original page. Unknown
page formats retain the unchanged original link and disclose a manual timestamp.
Source navigation uses existing text, link and spacing styles, without a new
color system. Playback preserves a focused virtual subtitle button and its scroll
position; automatic following resumes after focus leaves only if Follow remains
enabled. Current subtitle buttons expose `aria-current="time"` as well as the
existing visible selection. Explicit Home/End/arrow navigation remains bounded.
Opt-in note following clears the measured toolbar and reader strip without
moving already unobscured claims. Its scoped scroll margin retains the 140px
heading minimum and measured sticky height plus 12px. Fitting blocks center in
that remaining space; oversized blocks show their start. No automatic scrolling
occurs when the chrome leaves no usable space or note focus/selection is active.
Transcript previews explicitly identify source sampling, possible gaps and
truncation, never semantic keypoints. Failed summary and transcript-draft states
surface the existing source panel beside retry; timestamp controls name their
context action. Grounding rejection points to source context and processing
records without suggesting that retry repairs transcription or verifies facts.

## Motion and accessibility

Preserve the motion that communicates state:

- Button/background/border/shadow hover: 140ms ease.
- Disclosure chevron: 150ms ease.
- Mobile sidebar left position: 180ms.
- Dialog entry: 120ms ease-out, from translateY(7px) scale(0.99).
- Backdrop entry: 160ms ease-out; `#15151555`, blur 3px.
- Assistant working dots: 1.2s ease-in-out with 160ms stagger; text accompanies it.

`prefers-reduced-motion: reduce` disables motion and smooth scrolling. Reduced
transparency uses an opaque `#F5F6F3` light / `#252525` dark backdrop. Reading,
transcript, form, code, and table surfaces stay opaque. No information relies only
on color, blur, or animation. Check readable text at >=4.5:1 contrast and large
text / essential graphics at >=3:1. New touch controls target 44px; current compact
controls require a dedicated accessibility pass rather than an unreviewed global
resize.

## Extension handoff

Use the paper, ink and clay palette in both themes. The video title uses the
same serif family as the reader. Separate connection, source and send controls
with spacing and rules. Stack the processing choices below 270px.
The default side panel shows the video title, any known Bilibili part, subtitle
status, mode choices, and send action. Place the requested origin and actual
data destination immediately before sending. Subtitle extraction identifies
the local recipient and states that no model is called. Model routes name the configured destination and say
when workspace confirmation is required. Keep the full page-data and cookie
scope in one disclosure. Use 16px text for the destination and allow long model
names to wrap. Show a selected clip range even when the controls are folded.
Changing clip bounds prepares a new handoff. A new video or part clears the
previous search, playback position and handoff feedback. Reject late responses
from an earlier source. Keep the mode buttons usable with a keyboard.

The optional range accepts seconds, minute and hour timecodes, decimal
fractions and both colon forms. Provide both a start and an end action for
the current playback position. Keep a failed handoff bound to the reviewed
source and range. Show actionable input errors next to the relevant control.

The desktop workspace initiates pairing with one 8-digit code. The user
enters it in the extension after checking the address. Give the lifetime,
the authorized operations, and a way to cancel or revoke a single profile.
Keep the pairing panel legible at phone widths, using 16px text and 44px
actions. Multiple eligible workspaces require an explicit choice. Opening
a browser panel alone cannot authorize a workspace connection.

## Public website

The static homepage and the privacy and security documents share `site/home.css`.
They follow the operating system's light or dark setting using the workspace's
semantic palette. The existing self-hosted `LearnNote Site Sans` subset and the
Chinese system font stack also work offline. Keep paragraph, caption, and control
text at 16px or larger. Focus rings, 44px minimum primary navigation targets,
reduced-motion and forced-colors support apply across the site.

The two-column homepage pairs the Windows and sample links with observations
from the bundled microclimate lesson. Visitors can compare road and air readings,
follow 00:44 or 01:05 into the matching original video and caption, and try a
personal reflection held only in the page. The learner can explicitly download
the note as Markdown with the saved reflection and both source links. Leave the
action out while editing and when JavaScript is unavailable. Drafts never enter
the download. Shared cue links and browser history
keep the measurement choice, quotation, captions and clip in sync. Enter and
Space both activate the selected tab. Explicit clip selections add one history
entry, so Back and Forward move between the two excerpts without losing the note. Keep the example readable without
JavaScript and stop the clip when readers leave its tab. Capture the actual
sample note and its source dialog in both themes, label the pictured version,
and retain the last verified public download tag during release preparation.
The layout stacks below 850px and the download choices stack below 620px.

## Required visual review

Run `node scripts/design-visual-acceptance.cjs http://127.0.0.1:8765 build/design-ui`
against an isolated local fixture backend with actual installed Edge. It records
1280, 1440, 768, and 390px at light/dark with the note sidebar open/closed; captures
home, populated reader, empty search, empty assistant, create dialog, and settings;
and checks horizontal overflow, reader centering, footer bounds, the hidden drawer
shadow, and assistant header wrapping. Four additional assistant captures use
195x422 CSS pixels for effective 200% reflow of a 390x844 area; this is not native
browser zoom. Actual wheel input reveals the empty-history explanation and
composer; both scroll positions are captured in each theme (76 PNGs total,
including the eight utility-menu states).
View the PNGs. Geometry assertions are not
an aesthetic approval. The existing study-product gate separately covers effective
200% viewport scaling, reduced effects, forced colors, and source workflows.

For changes, compare before/after with the same fixture and preferences, inspect
title/body hierarchy, equal gutters, optical balance, button alignment, dialog
headers/footers, open/closed panels, empty/loading/error states, focus, and motion.
Validate Close/Cancel/Escape and repeated navigation. A full-page screenshot alone
is insufficient: inspect viewport captures at readable size. Report missing
widths/states and browser limits explicitly.

## Product references

- [Anthropic Skills](https://github.com/anthropics/skills) informed the structured
  instructions, scope and example in the catalog. LearnNote keeps its own
  identity and uses first-party lesson materials.
- [Readwise Reader](https://docs.readwise.io/reader/docs/faqs/videos) informed
  the time-linked transcript. [Google's source-based notebook](https://support.google.com/gemininotebook/answer/16179559)
  informed explicit source selection and the route back from an answer.
- [Goodnotes](https://support.goodnotes.com/hc/en-us/articles/9489290046607-Use-the-Tape-Tool-to-hide-and-reveal-content)
  informed the decision to reveal answers on demand. The
  [earlier audit](docs/qa/20261012-design-baseline.md) is retained for historical comparison.
