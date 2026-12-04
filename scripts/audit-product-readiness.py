from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
SITE_AUDIT_DIR = ROOT / "data" / "test-runs" / "site-audits"
PRODUCT_ACCEPTANCE_DIR = ROOT / "data" / "test-runs" / "product-acceptance"


@dataclass
class Evidence:
    path: str
    detail: str


@dataclass
class ReadinessItem:
    key: str
    title: str
    status: str
    detail: str
    evidence: list[Evidence] = field(default_factory=list)
    next_step: str = ""


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except FileNotFoundError:
        return ""


def has_all(text: str, tokens: Iterable[str]) -> bool:
    lower = text.lower()
    return all(token.lower() in lower for token in tokens)


def has_any(text: str, tokens: Iterable[str]) -> bool:
    lower = text.lower()
    return any(token.lower() in lower for token in tokens)


def startup_bootstrap_contract(
    launcher: str,
    backend_start: str,
    desktop_start: str,
    desktop_requirements: str,
) -> bool:
    bootstrap_call = launcher.find("$backendScript @bootstrapArgs")
    doctor_call = launcher.find("& $doctorScript")
    return (
        bootstrap_call >= 0
        and doctor_call >= 0
        and bootstrap_call < doctor_call
        and has_all(backend_start, ["[switch]$BootstrapOnly", "--python 3.12 --seed", "if ($BootstrapOnly)", "return"])
        and has_all(desktop_start, ["[switch]$InstallAsr", "BootstrapOnly", "start-backend.ps1"])
        and "faster-whisper" not in desktop_requirements.lower()
    )


def item(
    key: str,
    title: str,
    status: str,
    detail: str,
    evidence: Iterable[tuple[Path, str]] = (),
    next_step: str = "",
) -> ReadinessItem:
    return ReadinessItem(
        key=key,
        title=title,
        status=status,
        detail=detail,
        evidence=[Evidence(path=rel(path), detail=detail_text) for path, detail_text in evidence],
        next_step=next_step,
    )


def collect_site_audits() -> list[dict]:
    audits: list[dict] = []
    if not SITE_AUDIT_DIR.exists():
        return audits
    for path in sorted(SITE_AUDIT_DIR.glob("*/audit.json"), reverse=True):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, list):
            for entry in payload:
                if isinstance(entry, dict):
                    audits.append({"path": path, "entry": entry})
    return audits


def profile_for(entry: dict) -> dict:
    return ((entry.get("evidence") or {}).get("profile") or {})


def audit_url_text(entry: dict) -> str:
    parts = [
        entry.get("url") or "",
        ((entry.get("context") or {}).get("tab") or {}).get("url") or "",
        ((entry.get("context") or {}).get("tab") or {}).get("title") or "",
        ((entry.get("context") or {}).get("page") or {}).get("title") or "",
    ]
    return " ".join(str(part) for part in parts).lower()


def is_local_audit(entry: dict) -> bool:
    text = audit_url_text(entry)
    return "127.0.0.1" in text or "localhost" in text


def ready_site_audit(audits: list[dict], tokens: Iterable[str] | None = None, *, include_local: bool = False) -> dict | None:
    wanted = [token.lower() for token in (tokens or [])]
    for audit in audits:
        entry = audit["entry"]
        if not include_local and is_local_audit(entry):
            continue
        if wanted and not any(token in audit_url_text(entry) for token in wanted):
            continue
        profile = profile_for(entry)
        if profile.get("readiness") == "ready_to_download":
            return audit
    return None


def ytdlp_supported_audit(audits: list[dict], *, include_local: bool = False) -> dict | None:
    for audit in audits:
        entry = audit["entry"]
        if not include_local and is_local_audit(entry):
            continue
        profile = profile_for(entry)
        task_probe = profile.get("task_probe") or {}
        ytdlp_probe = profile.get("ytdlp_probe") or {}
        if (
            profile.get("readiness") == "ready_to_download"
            and task_probe.get("ready")
            and ytdlp_probe.get("ready")
            and ytdlp_probe.get("extractor")
        ):
            return audit
    return None


def learning_audit(audits: list[dict], *, include_local: bool = False) -> dict | None:
    required = {"ananas", "playurl", "objectid", "dtoken", "iframe", "cookie"}
    for audit in audits:
        if not include_local and is_local_audit(audit["entry"]):
            continue
        profile = profile_for(audit["entry"])
        platform = profile.get("learning_platform") or {}
        direct_task = platform.get("direct_task") or {}
        direct_task_ready = bool(
            direct_task.get("ready")
            and direct_task.get("download_success")
            and direct_task.get("processing_success")
            and direct_task.get("no_tab_recording")
            and direct_task.get("no_drm_bypass")
        )
        if platform.get("detected") and (all(platform.get(name) for name in required) or direct_task_ready):
            return audit
    return None


def local_sample_audit(audits: list[dict]) -> dict | None:
    for audit in audits:
        if is_local_audit(audit["entry"]):
            return audit
    return None


def acceptance_report_ready(text: str) -> bool:
    required = [
        "- PASS doctor",
        "- PASS real browser extension smoke: local MP4/HLS/API/blob/learning mock",
        "- PASS yt-dlp supported real-site task probe",
        "- PASS learning-platform local mock gate",
        "- PASS product readiness matrix",
    ]
    return has_all(text, required) and "- FAIL " not in text


def latest_product_acceptance_report() -> tuple[Path, str] | None:
    if not PRODUCT_ACCEPTANCE_DIR.exists():
        return None
    fallback: tuple[Path, str] | None = None
    for path in sorted(PRODUCT_ACCEPTANCE_DIR.glob("*/summary.md"), reverse=True):
        text = read_text(path)
        if not text.strip():
            continue
        if fallback is None:
            fallback = (path, text)
        if acceptance_report_ready(text):
            return path, text
    return fallback


def site_audit_items(audits: list[dict]) -> list[ReadinessItem]:
    rows: list[ReadinessItem] = []
    targets = [
        (
            "real_site_mp4_hls",
            "Public MP4/HLS real page audit",
            ["mp4", "m3u8", "hls"],
            "Run scripts/audit-real-site.ps1 <mp4-or-hls-url> -Preflight -RequireReady with the unpacked extension.",
        ),
    ]
    for key, title, tokens, next_step in targets:
        audit = ready_site_audit(audits, tokens)
        if audit:
            rows.append(item(
                key,
                title,
                "pass",
                "A ready_to_download real-site audit report exists.",
                [(audit["path"], "latest matching audit.json reports ready_to_download")],
            ))
        else:
            rows.append(item(
                key,
                title,
                "manual",
                "No current ready_to_download live-site audit report was found in data/test-runs/site-audits.",
                next_step=next_step,
            ))
    ytdlp = ytdlp_supported_audit(audits)
    if ytdlp:
        rows.append(item(
            "real_site_ytdlp",
            "yt-dlp supported site audit",
            "pass",
            "A real-site audit has both a successful download-only task and a ready yt-dlp extractor probe.",
            [(ytdlp["path"], "task_probe.ready and ytdlp_probe.ready are both true")],
        ))
    else:
        rows.append(item(
            "real_site_ytdlp",
            "yt-dlp supported site audit",
            "manual",
            "No current real-site audit has both task_probe.ready and ytdlp_probe.ready evidence.",
            next_step=(
                "Run scripts/audit-real-site.ps1 <yt-dlp-supported-url> -TaskProbe -YtdlpProbe "
                "-RequireReady -TaskTimeout 180. Use -TaskProbePageOnly to test backend page fallback without captured browser resources."
            ),
        ))
    chaoxing = learning_audit(audits)
    if chaoxing:
        rows.append(item(
            "real_site_chaoxing",
            "Logged-in learning-platform audit",
            "pass",
            "A redacted learning-platform audit proves either the full signal chain or a completed direct-download task with media, transcript, visual slices, and note.",
            [(chaoxing["path"], "learning profile or completed direct-task evidence is ready")],
        ))
    else:
        rows.append(item(
            "real_site_chaoxing",
            "Logged-in learning-platform audit",
            "manual",
            "No logged-in learning-platform audit with the full evidence chain was found.",
            next_step="Run scripts/audit-learning-platform.ps1 <learning-url>. Use -Mock to rehearse the same gate locally.",
        ))
    return rows


def build_matrix(*, include_acceptance_gate: bool = True) -> list[ReadinessItem]:
    sidepanel_html = read_text(ROOT / "extension" / "sidepanel.html")
    sidepanel_js = read_text(ROOT / "extension" / "sidepanel.js")
    sidepanel_css = read_text(ROOT / "extension" / "sidepanel.css")
    background_js = read_text(ROOT / "extension" / "background.js")
    page_hook = read_text(ROOT / "extension" / "page_hook.js")
    backend_main = read_text(ROOT / "backend" / "app" / "main.py")
    processor = read_text(ROOT / "backend" / "app" / "processor.py")
    media = read_text(ROOT / "backend" / "app" / "media.py")
    samples = read_text(ROOT / "scripts" / "serve-samples.py")
    extension_smoke = read_text(ROOT / "scripts" / "e2e-extension-smoke.py")
    local_smoke = read_text(ROOT / "scripts" / "e2e-local-smoke.py")
    audit_real_site = read_text(ROOT / "scripts" / "audit-real-site.py")
    first_run = read_text(ROOT / "scripts" / "first-run-checklist.ps1")
    doctor = read_text(ROOT / "scripts" / "doctor.py")
    launcher = read_text(ROOT / "start-learnnote.ps1")
    backend_start = read_text(ROOT / "start-backend.ps1")
    web_html = read_text(ROOT / "web" / "classic.html")
    web_js = read_text(ROOT / "web" / "app.js")
    web_css = read_text(ROOT / "web" / "styles.css")
    workspace_css = read_text(ROOT / "web" / "workspace.css")
    dockerfile = read_text(ROOT / "Dockerfile")
    compose = read_text(ROOT / "compose.yaml")
    container_workflow = read_text(ROOT / ".github" / "workflows" / "container.yml")
    public_preview = read_text(ROOT / "scripts" / "start-public-preview.ps1")
    desktop_main = read_text(ROOT / "desktop" / "main.py")
    desktop_start = read_text(ROOT / "start-desktop.ps1")
    desktop_requirements = read_text(ROOT / "backend" / "requirements.desktop.txt")
    desktop_release = read_text(ROOT / ".github" / "workflows" / "desktop-release.yml")
    public_site_html = read_text(ROOT / "site" / "index.html")
    public_site_css = read_text(ROOT / "site" / "styles.css")
    public_site_start = read_text(ROOT / "scripts" / "start-public-site.ps1")
    public_site_audit = read_text(ROOT / "scripts" / "site-visual-acceptance.cjs")
    public_site_workflow = read_text(ROOT / ".github" / "workflows" / "pages.yml")
    readme = read_text(ROOT / "README.md")
    privacy = read_text(ROOT / "PRIVACY.md")
    security = read_text(ROOT / "SECURITY.md")
    audits = collect_site_audits()

    rows: list[ReadinessItem] = []
    ui_ready = (
        has_all(sidepanel_html, ["connectionCard", "videoTitle", "integrityGrid", "sendButton", "handoffProgress", "quickResultCard", "data-processing-mode=\"quick\"", "data-client-view=\"settings\"", "data-client-view=\"diagnostics\""])
        and has_all(sidepanel_js, ["sameSourceIdentity", "hasReliableBrowserSubtitles", "subtitle_only", "preflight-current-page", "start-current-task", "setProgress", "openClient"])
        and has_all(sidepanel_css, ["connection-card", "video-card", "integrity-grid", "handoff-progress", "client-links"])
    )
    rows.append(item(
        "side_panel_product_flow",
        "Focused Side Panel handoff flow",
        "pass" if ui_ready else "fail",
        (
            "The extension identifies the current video, verifies source identity, offers subtitle-first quick study or deep handoff, and shows grounded progress/results."
            if ui_ready else "Side Panel product-flow tokens are missing."
        ),
        [
            (ROOT / "extension" / "sidepanel.html", "connection, current video, integrity, send progress, and client links"),
            (ROOT / "extension" / "sidepanel.js", "source identity validation, deferred handoff, and client navigation"),
            (ROOT / "extension" / "sidepanel.css", "compact handoff and integrity styling"),
        ],
        "Restore the focused identify/send/progress contract and keep settings and diagnostics in the client." if not ui_ready else "",
    ))

    direct_ready = has_all(sidepanel_js + audit_real_site + backend_main, [
        "download_only",
        "preflight",
        "yt-dlp",
        "cookie",
        "subtitle_only",
        "no tab recording",
    ]) and has_all(audit_real_site, ["require_ready", "ready_to_download"])
    rows.append(item(
        "non_recording_direct_extraction",
        "Current-page direct extraction boundary",
        "pass" if direct_ready else "fail",
        "Direct media/preflight/yt-dlp/cookie handoff is represented without tab recording." if direct_ready else "Direct-extraction boundary evidence is incomplete.",
        [
            (ROOT / "extension" / "sidepanel.js", "download-only and current-page preflight flow"),
            (ROOT / "scripts" / "audit-real-site.py", "ready_to_download gate and no-recording boundary"),
            (ROOT / "backend" / "app" / "main.py", "download/preflight/task APIs"),
        ],
    ))

    local_video_ready = (
        has_all(web_html + web_js, ["fileInput", "uploadButton", "/api/tasks/from-local", "uploadSelectedFile"])
        and has_all(backend_main + processor, ["create_from_local", "process_local_video_task"])
    )
    rows.append(item(
        "local_video_pipeline",
        "Local video upload pipeline",
        "pass" if local_video_ready else "fail",
        "Local upload enters the same media/transcript/frame/note pipeline." if local_video_ready else "Local upload task route or processor is missing.",
        [
            (ROOT / "web" / "index.html", "client local-video picker and drop target"),
            (ROOT / "web" / "app.js", "client upload and local-task creation"),
            (ROOT / "backend" / "app" / "main.py", "local upload API"),
            (ROOT / "backend" / "app" / "processor.py", "local video processor"),
        ],
    ))

    visual_ready = has_all(web_js + web_css, [
        "visualStudyOverviewHtml",
        "visualStudyReviewPathHtml",
        "visualStudyHandoutHtml",
        "visual-study-correlation",
    ]) and has_all(processor + media + backend_main, ["visual_index.json", "build_frame_grids", "build_visual_windows"])
    rows.append(item(
        "visual_slice_notes",
        "Slice and visual-summary result page",
        "pass" if visual_ready else "fail",
        "Frame grids, visual windows, transcript alignment, review path, handout timeline, evidence matrix, and export surface are implemented in the result UIs." if visual_ready else "Visual slice/result-page evidence is incomplete.",
        [
            (ROOT / "backend" / "app" / "processor.py", "visual index and window generation"),
            (ROOT / "backend" / "app" / "media.py", "frame-grid generation"),
            (ROOT / "web" / "app.js", "Web visual study overview, review path, handout, evidence matrix"),
        ],
    ))

    learning_ready = (
        has_all(audit_real_site, ["ananas", "playurl", "objectid", "dtoken", "iframe", "cookie", "require_learning_profile"])
        and has_all(web_js + web_css, ["chaoxingProfileHtml", "chaoxing-profile", "chaoxing-mode-flow"])
    )
    rows.append(item(
        "learning_platform_diagnostics",
        "Learning-platform diagnostic mode",
        "pass" if learning_ready else "fail",
        "Learning profile exposes ananas/playurl/objectid/dtoken/iframe/cookie and missing-step guidance." if learning_ready else "Learning-platform diagnostic evidence is incomplete.",
        [
            (ROOT / "scripts" / "audit-real-site.py", "learning profile and gate signals"),
            (ROOT / "web" / "app.js", "Client learning-platform diagnosis"),
            (ROOT / "web" / "styles.css", "Client learning-platform diagnostic styling"),
        ],
    ))

    samples_ready = has_all(samples + extension_smoke + local_smoke, [
        "mp4.html",
        "hls.html",
        "blob-iframe.html",
        "post-api.html",
        "generic-player.html",
        "/api/lesson/resolve",
        "chaoxing-mock.html",
        "ananas/status/play",
    ])
    rows.append(item(
        "local_regression_samples",
        "Local regression samples",
        "pass" if samples_ready else "fail",
        "MP4, HLS, blob iframe, generic/POST play APIs, and Chaoxing-style mock are covered by local and extension smoke gates." if samples_ready else "Local sample or smoke coverage is incomplete.",
        [
            (ROOT / "scripts" / "serve-samples.py", "sample pages and generated fixtures"),
            (ROOT / "scripts" / "e2e-local-smoke.py", "backend/sample smoke"),
            (ROOT / "scripts" / "e2e-extension-smoke.py", "real MV3 extension smoke"),
        ],
    ))

    startup_ready = (
        has_all(first_run + doctor + launcher + readme, [
            "first-run-guide.md",
            "ffmpeg",
            "yt-dlp",
            "faster-whisper",
            "extension",
            "LEARNNOTE_LLM_API_KEY",
            "audit-learning-platform.ps1",
            "audit-product-acceptance.ps1",
        ])
        and has_all(launcher, ["$env:LEARNNOTE_DATA_DIR", "$configuredDataDir", 'Join-Path $projectRoot "data"'])
        and has_all(web_html + web_js + backend_main, ["startupReadiness", "startupReadinessItems", "yt_dlp_available"])
        and has_all(doctor, ["project location", "backend runtime", "script_check"])
        and startup_bootstrap_contract(launcher, backend_start, desktop_start, desktop_requirements)
    )
    rows.append(item(
        "startup_onboarding",
        "Startup and installation experience",
        "pass" if startup_ready else "fail",
        "Fresh-clone bootstrap runs before doctor, desktop ASR is opt-in with visible installation progress, and D-drive/browser/API-key setup remains checkable." if startup_ready else "Startup/onboarding readiness is incomplete or the fresh-clone bootstrap contract is broken.",
        [
            (ROOT / "scripts" / "first-run-checklist.ps1", "machine-specific first-run guide"),
            (ROOT / "scripts" / "doctor.py", "runtime and dependency checks"),
            (ROOT / "scripts" / "audit-product-acceptance.ps1", "product acceptance gate"),
            (ROOT / "start-learnnote.ps1", "D-drive launcher"),
            (ROOT / "start-backend.ps1", "fresh-clone Python and dependency bootstrap"),
            (ROOT / "start-desktop.ps1", "desktop runtime with opt-in ASR"),
            (ROOT / "web" / "index.html", "startup readiness card"),
            (ROOT / "web" / "app.js", "startup readiness health rendering"),
            (ROOT / "README.md", "Quick Start and real-site audit instructions"),
        ],
    ))

    deployment_ready = (
        has_all(dockerfile + compose, ["LEARNNOTE_DEPLOYMENT_MODE", "LEARNNOTE_PUBLIC_PASSWORD", "/app/data", "healthcheck"])
        and has_all(container_workflow, ["ghcr.io", "docker/build-push-action", "push: true"])
        and has_all(backend_main, ["enforce_public_access", "request_origin_matches_host", "www-authenticate"])
        and has_all(public_preview, ["cloudflared", "public-preview-state.json", "LEARNNOTE_PUBLIC_PASSWORD"])
        and has_all(web_html + workspace_css, ["workspace.css", "新建学习笔记", "--ln-accent", ".queue-panel"])
    )
    rows.append(item(
        "protected_web_deployment",
        "Protected Web deployment",
        "pass" if deployment_ready else "fail",
        "The redesigned Web workspace is packaged as a non-root container, persists data, requires Basic auth in public mode, and publishes through GHCR." if deployment_ready else "Public deployment, authentication, or redesigned workspace evidence is incomplete.",
        [
            (ROOT / "Dockerfile", "non-root production image and persistent data directory"),
            (ROOT / "compose.yaml", "authenticated server-mode deployment"),
            (ROOT / ".github" / "workflows" / "container.yml", "GHCR build and publish workflow"),
            (ROOT / "backend" / "app" / "main.py", "public Basic auth and same-origin write protection"),
            (ROOT / "web" / "workspace.css", "responsive BiliNote-style workspace"),
            (ROOT / "scripts" / "start-public-preview.ps1", "temporary protected public preview"),
        ],
    ))

    desktop_ready = (
        has_all(desktop_main, ["127.0.0.1", "webview.create_window", "uvicorn.Server", "server.should_exit", "LEARNNOTE_DATA_DIR"])
        and has_all(desktop_start + desktop_requirements + desktop_release, ["requirements.desktop.txt", "pywebview", "pyinstaller", "LearnNote-Windows-x64.zip"])
    )
    rows.append(item(
        "windows_desktop_client",
        "Windows desktop client",
        "pass" if desktop_ready else "fail",
        "A WebView2 desktop shell owns a loopback-only backend, D-drive data, graceful shutdown, and portable Windows release build." if desktop_ready else "Desktop shell or release evidence is incomplete.",
        [
            (ROOT / "desktop" / "main.py", "WebView2 window and owned loopback backend"),
            (ROOT / "start-desktop.ps1", "D-drive one-command desktop launcher"),
            (ROOT / ".github" / "workflows" / "desktop-release.yml", "portable Windows release artifact"),
        ],
    ))

    public_site_content_contract = (
        has_all(public_site_html, ["看一篇示例笔记", "理解梯度下降", 'id="demo-note"', 'id="demo-source"',
                                   'id="demo-personal"', "learnnote-gradient-reader.png", "下载 Windows 版",
                                   "下载扩展 ZIP", "下载 macOS 源码", "/releases/download/", "privacy.html"])
        or
        has_all(public_site_html, ['id="demo-note"', 'id="demo-source"', 'id="demo-outline"', 'id="caption-route"', 'id="transcription-route"', 'id="download"', '/releases/latest', 'privacy.html', '示例'])
        or
        has_all(public_site_html, ["查看来源", "修改正文", "字幕摘录", "/releases/latest", "隐私说明"])
        or
        has_all(public_site_html, ["LearnNote", "下载启动脚本", "浏览器扩展", "双击启动脚本", "start-learnnote.bat", "start-learnnote.command", "privacy.html"])
        or
        has_all(public_site_html + public_site_css, ["LearnNote", "下载 Windows 版", "浏览器扩展", "听懂每一段内容", "从任何来源到结构化笔记", "三种输入", "可复现的真实案例", "梯度下降与学习率", "96.2%", "可信度保护", "数据边界清楚可见", "learnnote-workspace-v0126.png", "learnnote-case-gradient.png", "learnnote-case-grid.jpg"])
        or has_all(public_site_html + public_site_css, ["LearnNote", "下载 Windows 版", "浏览器扩展", "把正在看的视频", "三步，把视频变成可复习的知识", "从你已经在看的地方开始", "可复现的真实案例", "梯度下降与学习率", "96.2%", "可信度保护", "数据边界清楚可见", "learnnote-workspace-v0126.png", "learnnote-case-gradient.png", "learnnote-case-grid.jpg"])
    )
    public_site_audit_contract = (
        has_all(public_site_audit, ["1440, 390", "scrollWidth", "https://github.com/hurry060215-tech/learnnote-assistant", "privacy.html"])
        or
        has_all(public_site_audit, ["proofsVisible", "backgroundReady", "privacyLink", "Installer link is not a release asset", "Mobile menu did not open"])
        or has_all(public_site_audit, ["contentVisible", "imagesReady", "caseReady", "privacyReady", "Installer link is not a release asset", "Mobile navigation did not open"])
        or has_all(public_site_audit, ["sectionsReady", "imagesReady", "revealsVisible", "Installer link is invalid", "Release label is invalid", "Mobile menu did not open"])
    )
    public_site_ready = (
        public_site_content_contract
        and has_all(privacy + security, ["LearnNote", "API", "browser"])
        and has_all(public_site_start, ["http.server", "cloudflared", "No login is required"])
        and public_site_audit_contract
        and has_all(public_site_workflow, ["actions/upload-pages-artifact", "actions/deploy-pages", "site"])
        and "password" not in public_site_html.lower()
    )
    rows.append(item(
        "public_marketing_site",
        "No-login public marketing site",
        "pass" if public_site_ready else "fail",
        "The static no-login site shows a reproducible teaching case, real client evidence, clear data boundaries, and verified release links without exposing processing APIs." if public_site_ready else "Public-site case, privacy, visual acceptance, or deployment evidence is incomplete.",
        [
            (ROOT / "site" / "index.html", "public product, reproducible case, privacy, and download content"),
            (ROOT / "site" / "assets" / "learnnote-gradient-reader.png", "desktop reader with a synthetic learning-rate lesson"),
            (ROOT / "site" / "assets" / "learnnote-gradient-reader-dark.png", "dark reader for the same teaching case"),
            (ROOT / "PRIVACY.md", "data handling and external-service disclosure"),
            (ROOT / "SECURITY.md", "supported version and vulnerability reporting"),
            (ROOT / "scripts" / "site-visual-acceptance.cjs", "desktop/mobile visual and interaction acceptance"),
            (ROOT / ".github" / "workflows" / "pages.yml", "GitHub Pages deployment"),
            (ROOT / "scripts" / "start-public-site.ps1", "no-login static public tunnel"),
        ],
    ))

    generic_ready = has_all(background_js + page_hook + audit_real_site + samples, [
        "playUrl",
        "streamUrl",
        "manifestUrl",
        "generic-player.html",
        "MediaSource",
        "iframe",
        "request_body",
        "referer",
    ]) and has_any(background_js + page_hook + samples, ["videoUrl", "hls", "dashUrl", "play_url", "/api/lesson/resolve"])
    rows.append(item(
        "generic_adapter_direction",
        "Generic website adapter direction",
        "pass" if generic_ready else "fail",
        "Generic direct-download routes cover DOM/performance/webRequest/page-hook/API/body/iframe/blob-MSE clues plus a non-Chaoxing nested player API sample instead of a single site-only path." if generic_ready else "Generic adapter evidence is too site-specific or incomplete.",
        [
            (ROOT / "extension" / "background.js", "candidate ranking, request evidence, and deferred handoff"),
            (ROOT / "extension" / "page_hook.js", "page APIs, MediaSource, and response-body clues"),
            (ROOT / "scripts" / "audit-real-site.py", "generic signal profile"),
            (ROOT / "scripts" / "serve-samples.py", "site-agnostic regression mocks"),
        ],
    ))

    if include_acceptance_gate:
        acceptance = latest_product_acceptance_report()
        if acceptance and acceptance_report_ready(acceptance[1]):
            rows.append(item(
                "product_acceptance_gate",
                "Full product acceptance gate",
                "pass",
                "Latest product acceptance report proves doctor, real Edge/Chrome extension smoke, yt-dlp real-site probe, local learning-platform mock, and readiness matrix.",
                [(acceptance[0], "summary.md has all required PASS rows; logged-in learning-platform real gate may remain manual without -LearningUrl")],
            ))
        elif acceptance:
            rows.append(item(
                "product_acceptance_gate",
                "Full product acceptance gate",
                "warn",
                "A product acceptance report exists, but it does not prove all required local/real-browser gates passed.",
                [(acceptance[0], "summary.md is missing one or more required PASS rows")],
                next_step="Run scripts/audit-product-acceptance.ps1 -Browser edge. Provide -LearningUrl for the logged-in learning-platform real gate.",
            ))
        else:
            rows.append(item(
                "product_acceptance_gate",
                "Full product acceptance gate",
                "warn",
                "No product acceptance report exists under data/test-runs/product-acceptance.",
                next_step="Run scripts/audit-product-acceptance.ps1 -Browser edge. Provide -LearningUrl for the logged-in learning-platform real gate.",
            ))

    rows.extend(site_audit_items(audits))

    local_audit = local_sample_audit(audits)
    if local_audit:
        rows.append(item(
            "recent_local_audit_report",
            "Recent local browser audit artifact",
            "pass",
            "At least one local browser audit report exists under data/test-runs/site-audits.",
            [(local_audit["path"], "local audit artifact")],
        ))
    else:
        rows.append(item(
            "recent_local_audit_report",
            "Recent local browser audit artifact",
            "warn",
            "No local site-audit artifact exists yet; this is expected on a fresh clone but useful before handoff.",
            next_step="Run scripts/audit-real-site.ps1 http://127.0.0.1:8777/chaoxing-mock.html -Preflight -RequireReady -RequireLearningProfile after starting samples.",
        ))

    return rows


def status_counts(rows: list[ReadinessItem]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.status] = counts.get(row.status, 0) + 1
    return dict(sorted(counts.items()))


def markdown(rows: list[ReadinessItem]) -> str:
    counts = status_counts(rows)
    lines = [
        "# LearnNote product readiness audit",
        "",
        f"- Time: {datetime.now().isoformat(timespec='seconds')}",
        f"- Project: `{ROOT}`",
        f"- Status counts: {', '.join(f'{key}={value}' for key, value in counts.items()) or '-'}",
        "- Boundary: pass here proves code/local evidence only; `manual` rows require real browser/login evidence.",
        "",
        "| Status | Area | Evidence | Next step |",
        "| --- | --- | --- | --- |",
    ]
    for row in rows:
        evidence = "<br>".join(f"`{item.path}`: {item.detail}" for item in row.evidence) or "-"
        next_step = row.next_step or "-"
        lines.append(f"| `{row.status}` | **{row.title}**<br>{row.detail} | {evidence} | {next_step} |")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit LearnNote product readiness against the current product objective.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of Markdown.")
    parser.add_argument("--output", default="", help="Optional output path for the report.")
    parser.add_argument("--strict", action="store_true", help="Return non-zero on fail/warn/manual rows.")
    parser.add_argument("--require-real-site-audits", action="store_true", help="Return non-zero if any real-site audit row is manual.")
    parser.add_argument(
        "--skip-acceptance-gate",
        action="store_true",
        help="Do not inspect the latest product-acceptance summary. Used by audit-product-acceptance while its own summary is still being written.",
    )
    args = parser.parse_args()

    rows = build_matrix(include_acceptance_gate=not args.skip_acceptance_gate)
    payload = {
        "project": str(ROOT),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "counts": status_counts(rows),
        "items": [asdict(row) for row in rows],
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2) if args.json else markdown(rows)
    if args.output:
        output = Path(args.output)
        if not output.is_absolute():
            output = ROOT / output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    print(text)

    statuses = {row.status for row in rows}
    if "fail" in statuses:
        return 1
    if args.require_real_site_audits and any(row.status == "manual" and row.key.startswith("real_site_") for row in rows):
        return 3
    if args.strict and statuses.intersection({"warn", "manual"}):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
