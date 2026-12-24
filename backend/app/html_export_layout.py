"""Self-contained reading and print styles for exported notes and their preview."""


def reader_styles(settings: dict) -> str:
    """Use only normalized export settings. Page margins belong to each printed sheet."""
    return f"""
:root {{
  --font: "{settings['font_family']}", "Noto Sans SC", "Noto Sans CJK SC", "PingFang SC",
    "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", system-ui, sans-serif;
  --size: {settings['font_size']}pt;
  --leading: {settings['line_height']};
  --before: {settings['paragraph_before']}pt;
  --after: {settings['paragraph_after']}pt;
}}
@page {{
  size: A4 {settings['orientation']};
  margin: {settings['margin_top']}mm {settings['margin_right']}mm {settings['margin_bottom']}mm {settings['margin_left']}mm;
}}
""" + _STYLES


_STYLES = """
:root {
  color-scheme: light;
  --bg: #FAF9F5; --panel: #F0EDE4; --paper: #FFFEF9; --ink: #24231F;
  --muted: #5F5A50; --line: #D3CDBF; --accent: #A44127; --tint: #F4E4D8;
}
@media screen and (prefers-color-scheme: dark) {
  :root {
    color-scheme: dark;
    --bg: #211F1B; --panel: #302D26; --paper: #292620; --ink: #F4EDE1;
    --muted: #CBC1B1; --line: #575145; --accent: #F0A182; --tint: #473229;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--ink); font-family: var(--font);
  font-size: max(17px, 1rem, var(--size)); line-height: max(1.65, var(--leading));
}
main {
  margin: auto; max-width: 860px; min-height: 100vh; padding: clamp(24px,5vw,56px) clamp(12px,4vw,48px);
  background: var(--paper); overflow-wrap: anywhere;
}
h1, h2, h3, h4 {
  font-family: "Noto Serif SC", "Source Han Serif SC", Songti SC, STSong, SimSun, serif;
  line-height: 1.4; margin: 1.4em 0 .5em; text-wrap: pretty;
}
h1 { font-size: max(1.1em, clamp(1.6rem, 5vw, 2.375rem)); margin-top: 0; }
h2 { font-size: max(1.05em, 1.375rem); }
h3, h4 { font-size: max(1em, 1.125rem); }
p { margin: var(--before) 0 var(--after); }
a { color: var(--accent); text-underline-offset: .2em; }
a:hover, summary:hover, :target:not(details) { background: var(--tint); }
[id] { scroll-margin-block-start: 16px; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
ul, ol { padding-inline-start: 1.6em; }
li :is(ul, ol) { padding-inline-start: min(1.3em, 5vw); }
blockquote {
  margin: 1em 0; padding: .25em 0 .25em min(1em, 4vw);
  border-inline-start: 3px solid var(--accent);
}
.math { white-space: pre-wrap; margin: 1em 0; }
code { font-family: Consolas, monospace; }
pre, .table-scroll { overflow-x: auto; margin: 1em 0; }
pre { padding: min(1em, 4vw); background: var(--panel); tab-size: 4; }
table { width: 100%; border-collapse: collapse; }
@media screen {
  table:has(th:nth-child(5)) { width: max-content; min-width: 100%; }
  th, td { min-width: min(5em, 40vw); max-width: min(25em, 75vw); }
}
th, td {
  border: 1px solid var(--line); padding: .55em;
  text-align: start; vertical-align: top;
}
th { background: var(--panel); }
img { max-width: 100%; height: auto; }
figure { margin: 1.1em 0; }
.meta, figcaption, .image-note, footer { color: var(--muted); font-size: max(16px, 1rem, .9em); }
.source-review, .toc { margin: 1.25em 0; border-block: 1px solid var(--line); }
summary { font-weight: 600; cursor: pointer; min-height: 44px; padding-block: 9px; }
.toc ol { margin: 0 0 .5em; }
.toc li::marker { color: var(--muted); }
.toc a { display: block; min-height: 44px; padding-block: 8px; }
.toc-level-3 { padding-inline-start: min(1em, 4vw); }
footer { margin-top: 2em; border-top: 1px solid var(--line); padding-top: 1em; }
@media (forced-colors: active) {
  :focus-visible { outline-color: Highlight; }
  :target:not(details) { outline: 1px solid CanvasText; }
}
@media print {
  body { background: white; color: black; font-size: var(--size); line-height: var(--leading); }
  main { padding: 0; background: transparent; min-height: 0; max-width: none; }
  h1 { font-size: 2em; }
  h2 { font-size: 1.45em; }
  h3, h4 { font-size: 1.1em; }
  h1, h2, h3, h4, summary { break-after: avoid; }
  figure, tr, blockquote { break-inside: avoid; }
  .meta, figcaption, .image-note, footer { font-size: 1em; }
  summary, .toc a { min-height: 0; padding-block: .15em; }
  .toc a { display: inline; }
  details::details-content { content-visibility: visible; display: block; }
  pre, .table-scroll { overflow: visible; }
  pre { white-space: pre-wrap; }
  th, td { padding: .2em; }
}
"""
