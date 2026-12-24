from __future__ import annotations

import re
from pathlib import Path

from architecture_graph import dependency_cycles, python_import_edges
from classic_styles import classic_style_violations
from javascript_graph import javascript_violations, js_tokens


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "backend" / "app"
BOUNDARY_MODULES = {"library", "knowledge", "study", "integrations", "observability", "media_kinds", "summary_diagnostics", "media_candidate_ranking", "media_transport", "asr_pipeline", "local_video_task", "visual_pipeline", "page_text_pipeline", "transcript_pipeline", "note_pipeline", "task_artifacts", "media_source_context", "media_url_parsing", "media_json_discovery", "media_discovery", "media_manifests", "qa_evidence", "qa_passages", "qa_history", "task_archives", "task_recovery_guidance", "task_catalog_recovery", "model_data_consent", "deferred_task_consent", "task_projection_evidence", "selected_opinion_sources", "selected_opinion_qa"}
ROUTER_MODULES = {
    path.stem
    for path in (APP / "routers").glob("*.py")
    if path.stem != "__init__"
}
STATE_MODULES = {"downloader_policy", "processor_state"}
BOUNDARY_MODULES.add("diagnostic_report")
FORBIDDEN_FROM_BOUNDARY = {"main", "processor", "downloader"}
MODULE_SIZE_LIMITS = {
    "backend/app/diagnostic_report.py": 220,  # Read-only content-free report projection.
    "backend/app/diagnostic_fields.py": 60,  # Import-free shared document/report fields.
    "backend/app/community.py": 480,
    "backend/app/community_paging.py": 110,  # Bounded read-only snapshot paging.
    "web/community-browser.js": 110,  # One page plus source-bound controls.
    "backend/app/selected_opinion_sources.py": 190,
    "backend/app/selected_opinion_qa.py": 230,
    "backend/app/routers/selected_opinion_qa.py": 75,
    "backend/app/community_capture.py": 230,
    "backend/app/routers/community_capture.py": 80,
    "extension/community-source.js": 30,
    "extension/content-community.js": 125,
    "extension/background-community.js": 135,
    "extension/sidepanel-community.js": 130,
    "backend/app/model_data_consent.py": 80,
    "backend/app/deferred_task_consent.py": 80,
    "web/model-data-consent.js": 110,
    "web/data-migration-status.js": 75,  # Read-only post-restart receipt visibility.
    "web/data-migration.js": 170,  # Bounded native preview/confirmation controller and view.
    "web/platform-signals.js": 220,
    "web/cited-relations.js": 180,
    "web/course-episodes.js": 180,
    "web/course-episode-retry.js": 65,
    "backend/app/concept_relations.py": 240,
    "backend/app/concept_relation_sources.py": 220,
    "backend/app/concept_relation_snapshot.py": 130,
    "backend/app/routers/concept_relations.py": 90,
    "backend/app/main.py": 4270,
    "backend/app/grounding_literals.py": 190,  # Narrow literal-equivalence checks only.
    "backend/app/task_projection_evidence.py": 90,
    "backend/app/task_recovery_guidance.py": 451,
    "backend/app/downloader.py": 2520,
    "backend/app/processor.py": 1450,
    "web/app.js": 8769,
    "web/task-diagnostic-export.js": 105,  # Shared exact-byte preview; classic and installed desk.
    "web/visual-study.js": 387,
    "web/visual-window-evidence.js": 164,
    "web/styles.css": 12262,
    "backend/app/media_source_context.py": 300,
    "backend/app/media_url_parsing.py": 290,
    "backend/app/media_json_discovery.py": 440,
    "backend/app/media_discovery.py": 320,
    "backend/app/media_manifests.py": 150,
    "backend/app/qa_evidence.py": 400,
    "backend/app/qa_history.py": 130,
    "backend/app/task_archives.py": 140,
    "extension/page_hook.js": 2855,
    "extension/background.js": 1800,
    "extension/content.js": 1850,
    "extension/content-study-evidence.js": 110,
    "extension/source-identity.js": 200,  # #139: exact tab/frame/document seek identity.
    "extension/request-context.js": 260,
    "extension/cookie-context.js": 230,
    "extension/backend-transport.js": 125,
    "extension/content-media-hints.js": 405,
    "extension/sidepanel.js": 1523,
    "web/extension-pairing.js": 160,
    "backend/app/browser_access.py": 175,
    "backend/app/extension_pairing.py": 200,
    "extension/sidepanel-progress.js": 220,
    "extension/capture-classification.js": 290,
    "extension/capture-ranking.js": 320,
    "web/task-format.js": 210,
    "web/task-display.js": 225,
    "web/task-list.js": 215,
    "web/learning.js": 600,
    "web/personal-notes.js": 300,
    "web/courses.js": 500,
    "backend/app/courses.py": 400,
    "backend/app/course_comparison.py": 140,
    "backend/app/course_graph_export.py": 190,
    "backend/app/graph_snapshot.py": 320,
    "backend/app/routers/graph_snapshot.py": 90,
    "web/course-graph-snapshot.js": 380,
    "backend/app/local_ocr.py": 250,
    "backend/app/task_queue.py": 400,
    "backend/app/upload_limits.py": 250,
    "backend/app/progressive_sections.py": 180,
    "backend/app/partial_note_projection.py": 270,
    "backend/app/partial_outline_projection.py": 65,
    "backend/app/text_chunk_sections.py": 80,
    "backend/app/reading_notes.py": 115,
    "backend/app/catalog_guard.py": 120,  # Pre-open sidecar and schema-version safety checks.
    "backend/app/catalog_health.py": 70,
    "backend/app/catalog_snapshot.py": 180,
    "backend/app/catalog_recovery.py": 300,
    "backend/app/routers/catalog_recovery.py": 100,
    "backend/app/task_catalog_recovery.py": 330,
    "backend/app/routers/task_catalog_recovery.py": 50,
    "backend/app/routers/catalog_recovery_errors.py": 40,
    "web/material-catalog-recovery.js": 160,
    "web/task-catalog-recovery.js": 110,
    "web/catalog-recovery-view.js": 70,
}


# Existing deferred lifecycle hooks only. Never exempt a whole module or SCC.
# These are migration debt, not permission to introduce new dependency directions.
LEGACY_DEFERRED_EDGES = {
    ("app.library", "app.study"): "Remove review cards when deleting source evidence",
    ("app.storage", "app.task_queue"): "Cancel queued processing before deleting a task",
    ("app.task_queue", "app.range_learning"): "Dispatch a recovered range intent",
}
PURE_MODULE_DEPENDENCIES = {
    "diagnostic_fields": set(),
    "model_data_consent": {"models", "document_exports", "summary_outcome"},
    "concept_relations": {"concept_identity", "course_comparison", "graph_snapshot"},
    "course_comparison": {"concept_identity", "text_indices"},
    "text_indices": set(),
    "graph_snapshot": {"concept_identity", "course_comparison"},
    "media_source_context": {"models", "media_kinds", "media_candidate_ranking", "media_url_parsing"},
    "media_url_parsing": {"media_telemetry"},
    "media_telemetry": set(),
    "media_manifests": set(),
    "media_json_discovery": {"models", "media_kinds", "media_candidate_ranking", "media_url_parsing"},
    "media_discovery": {"models", "media_kinds", "media_candidate_ranking", "media_json_discovery", "media_url_parsing"},
    "qa_evidence": {"models", "transcript_passages", "qa_passages"},
    "qa_passages": {"markdown_structure", "review_prose"},
    "qa_history": {"models", "qa_evidence"},
    "task_recovery_guidance": {"models"},
    "task_archives": {"models", "export_privacy"},
    "export_privacy": set(),
    "models": {"app", "subtitle_probe"},
    "subtitle_probe": set(),
    "text_chunk_sections": {"reading_notes"},
    "reading_notes": {"models"},
}


def import_violations(app_root: Path = APP) -> list[str]:
    violations = []
    edges = python_import_edges(app_root)
    checked_edges = []
    for edge in edges:
        source = edge.source.removeprefix("app.")
        target = edge.target.removeprefix("app.")
        location = f"{edge.source}:{edge.line}"
        forbidden = FORBIDDEN_FROM_BOUNDARY if source in BOUNDARY_MODULES or source.startswith("routers.") else set()
        if source in STATE_MODULES:
            forbidden = forbidden | {"main"}
        if target in forbidden:
            violations.append(f"{location} imports forbidden {edge.target}")
        if source in PURE_MODULE_DEPENDENCIES and target not in PURE_MODULE_DEPENDENCIES[source]:
            violations.append(f"{location} crosses pure-module boundary into {edge.target}")
        reason = LEGACY_DEFERRED_EDGES.get((edge.source, edge.target))
        if reason and edge.deferred:
            continue
        checked_edges.append(edge)
    for cycle in dependency_cycles(checked_edges):
        violations.append("Python dependency cycle: " + " <-> ".join(cycle))
    return violations


# Keep the complete, explicitly listed extraction group bounded alongside its entry points.
# #269 adds strict credential-origin parsing after the unchanged #143 extraction.
EXTRACTED_BACKEND_BUDGET = 9300
EXTRACTED_BACKEND_MODULES = (
    "main", "downloader", "media_source_context", "media_url_parsing", "media_json_discovery",
    "media_discovery", "media_manifests", "qa_evidence", "qa_passages", "qa_history", "task_archives", "task_recovery_guidance",
    "deferred_task_consent",
)
# #139 adds independently reviewed seek identity checks; see ISSUE_TIMELINE_SYNC_20261009.md.
# #158 adds a bounded on-demand community collector and a separate local handoff.
# See ISSUE_COMMUNITY_CAPTURE_20261016.md for measured eager/on-demand costs.
EXTENSION_SCRIPT_BUDGET_BYTES = 355550
EXTENSION_CAPTURE_SCRIPTS = ("background.js", "content.js", "content-study-evidence.js", "page_hook.js", "capture-classification.js", "capture-ranking.js", "source-identity.js", "request-context.js", "cookie-context.js", "backend-transport.js", "content-media-hints.js", "community-source.js", "content-community.js", "background-community.js")
# Sidepanel code is loaded when its UI opens, separate from worker/content capture.
EXTENSION_COMMUNITY_UI_SCRIPTS = ("sidepanel-community.js",)
EXTENSION_COMMUNITY_UI_BUDGET_BYTES = 7500
CLASSIC_TASK_SCRIPT_BUDGET = 10238  # +28 interface and +12 guarded source-focus/navigation lines; see architecture record.
CLASSIC_TASK_SCRIPTS = ("app.js", "task-format.js", "task-display.js", "task-list.js", "platform-signals.js", "visual-window-evidence.js", "visual-study.js", "task-diagnostic-export.js")


def aggregate_size_violations() -> list[str]:
    lines = sum(len((APP / f"{name}.py").read_text(encoding="utf-8").splitlines()) for name in EXTRACTED_BACKEND_MODULES)
    violations = []
    if lines > EXTRACTED_BACKEND_BUDGET:
        violations.append(f"Extracted backend modules have {lines} lines; combined budget is {EXTRACTED_BACKEND_BUDGET}")
    size = sum((ROOT / "extension" / name).stat().st_size for name in EXTENSION_CAPTURE_SCRIPTS)
    if size > EXTENSION_SCRIPT_BUDGET_BYTES:
        violations.append(f"Extension capture scripts have {size} bytes; bundle budget is {EXTENSION_SCRIPT_BUDGET_BYTES}")
    ui_size = sum((ROOT / "extension" / name).stat().st_size for name in EXTENSION_COMMUNITY_UI_SCRIPTS)
    if ui_size > EXTENSION_COMMUNITY_UI_BUDGET_BYTES:
        violations.append(f"Extension community UI scripts have {ui_size} bytes; UI budget is {EXTENSION_COMMUNITY_UI_BUDGET_BYTES}")
    lines = sum(len((ROOT / "web" / name).read_text(encoding="utf-8").splitlines()) for name in CLASSIC_TASK_SCRIPTS)
    if lines > CLASSIC_TASK_SCRIPT_BUDGET:
        violations.append(f"Classic task scripts have {lines} lines; combined budget is {CLASSIC_TASK_SCRIPT_BUDGET}")
    return violations


# The 0.2.25 updater checks an exact asset list. Keep pairing in the side
# panel bundle while measuring its actual function body separately. No new
# capture code, worker bundle allowance or larger general UI allowance.
# Includes manual address validation and explicit choice between local libraries.
PAIRING_CONTROLLER_LIMIT = 235


def panel_pairing_lines(source: str) -> int:
    tokens = js_tokens(source)
    declarations = [index for index, item in enumerate(tokens)
                    if item.kind == "identifier" and item.value == "function"
                    and [t.value for t in tokens[index + 1:index + 5]] == ["createPanelPairing", "(", ")", "{"]]
    if len(declarations) != 1:
        return 0
    start = declarations[0]
    depth = 1
    for item in tokens[start + 5:]:
        if item.kind != "punctuation":
            continue
        if item.value == "{":
            depth += 1
        if item.value == "}":
            depth -= 1
            if not depth:
                return item.line - tokens[start].line + 1
    return 0


def module_size_violations() -> list[str]:
    violations: list[str] = []
    for relative, limit in sorted(MODULE_SIZE_LIMITS.items()):
        path = ROOT / relative
        source = path.read_text(encoding="utf-8")
        lines = len(source.splitlines())
        if relative == "extension/sidepanel.js":
            pairing_lines = panel_pairing_lines(source)
            if not 0 < pairing_lines <= PAIRING_CONTROLLER_LIMIT:
                violations.append(f"Side panel pairing must be a single function of at most {PAIRING_CONTROLLER_LIMIT} lines")
            lines -= pairing_lines
        if lines > limit:
            violations.append(f"{relative} has {lines} lines; limit is {limit}")
    # The shipped entry point and historical regression fixtures have separate budgets.
    # Legacy CSS is excluded by the desktop spec and enforced by release-tree audit.
    entry = (ROOT / "web/index.html").read_text(encoding="utf-8")
    active_names = set(re.findall(r'href="/web/([^"?]+\.css)', entry))
    if not active_names:
        violations.append("The runtime entry point must declare its local stylesheet")
    styles = list((ROOT / "web").glob("*.css"))
    runtime_lines = sum(len(path.read_text(encoding="utf-8").splitlines()) for path in styles if path.name in active_names)
    legacy_lines = sum(len(path.read_text(encoding="utf-8").splitlines()) for path in styles if path.name not in active_names)
    # Bounded TOC resize/settings and note editor controls retain the existing visual effects.
    # +17 lines for the bounded whole-note personal-review panel: existing
    # reading insets/tokens, wrapped touch targets and responsive alignment.
    # +64 bounded lines for the reader utility disclosure, compact personal-review
    # summary, unified empty assistant suggestions and responsive/focus states.
    # Existing reader controls retain one token system.
    # +5 migration-only lines for wrapped paths and 44px native-dialog controls.
    # +6 scoped shared diagnostic-preview wrapping/scroll/touch rules; no new tokens.
    # +1 keeps h4 with the existing readable heading-offset selector list.
    # +3 scoped active-claim scroll margin lines reuse measured sticky clearance.
    runtime_budget = 2310 + 17 + 64 + 5 + 6 + 1 + 3
    if runtime_lines > runtime_budget:
        violations.append(f"Runtime web CSS has {runtime_lines} lines; budget is {runtime_budget}")
    if legacy_lines > 23000:
        violations.append(f"Historical web CSS has {legacy_lines} lines; budget is 23000")
    return violations


def main() -> int:
    violations = import_violations() + javascript_violations(ROOT, EXTENSION_CAPTURE_SCRIPTS, CLASSIC_TASK_SCRIPTS) + classic_style_violations(ROOT) + module_size_violations() + aggregate_size_violations()
    if violations:
        print("Architecture boundary violations:")
        print("\n".join(violations))
        return 1
    print(f"Architecture boundaries pass: {len(BOUNDARY_MODULES)} boundary modules, {len(ROUTER_MODULES)} routers, {len(STATE_MODULES)} state modules, Python/JavaScript cycle graphs, classic script/CSS load order and aggregate budgets, and {len(MODULE_SIZE_LIMITS)} size guards checked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
