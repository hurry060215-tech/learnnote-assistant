from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import zipfile
from pathlib import Path


FORBIDDEN_PARTS = {"tests", "__pycache__", ".pytest_cache", ".venv", "node_modules"}
REQUIRED_EXTENSION_FILES = {
    "manifest.json",
    "background.js",
    "community-source.js",
    "background-community.js",
    "content-community.js",
    "sidepanel-community.js",
    "capture-classification.js",
    "capture-ranking.js",
    "source-identity.js",
    "request-context.js",
    "cookie-context.js",
    "backend-transport.js",
    "content-media-hints.js",
    "content.js",
    "content-study-evidence.js",
    "page_hook.js",
    "sidepanel.html",
    "sidepanel.css",
    "sidepanel.js", "sidepanel-progress.js",
    "i18n.js",
    "INSTALL.txt",
}
REQUIRED_EXTENSION_ICONS = {
    "icon16.png",
    "icon32.png",
    "icon48.png",
    "icon128.png",
}
REQUIRED_ROOT_FILES = {
    "LICENSE",
    "NOTICE",
    "PRIVACY.md",
    "README.md",
    "SECURITY.md",
    "SUPPORT.md",
    "THIRD_PARTY_NOTICES.md",
}
REQUIRED_BUNDLED_FILES = {
    Path("_internal/backend/app/fonts/noto-emoji/NotoEmoji.ttf"),
    Path("_internal/backend/app/fonts/noto-emoji/OFL.txt"),
    Path("_internal/backend/app/fonts/noto-emoji/README.md"),
    Path("_internal/web/release-notes.json"),
    Path("_internal/web/index.html"),
    Path("_internal/web/desk.css"),
    Path("_internal/web/desk.js"),
    Path("_internal/web/assistant-supplement.js"),
    Path("_internal/web/study-quiz.js"),
    Path("_internal/web/desk-api.js"),
    Path("_internal/web/personal-anchors.js"),
    Path("_internal/web/desk-tools.js"),
    Path("_internal/web/task-diagnostic-export.js"),
    Path("_internal/web/task-diagnostic-export.css"),
    Path("_internal/web/course-question.js"),
    Path("_internal/web/course-synthesis.js"),
    Path("_internal/web/course-episodes.js"),
    Path("_internal/web/course-episode-retry.js"),
    Path("_internal/web/course-concepts.js"),
    Path("_internal/web/course-graph-snapshot.js"),
    Path("_internal/web/desk-material-encoding.js"),
    Path("_internal/web/desk-material-batch.js"),
    Path("_internal/web/material-batch.js"),

    Path("_internal/web/material-ocr.js"),
    Path("_internal/pypdfium2_raw/pdfium.dll"),
    Path("_internal/pypdfium2_raw/version.json"),
    Path("_internal/pypdfium2/version.json"),
    Path("_internal/web/material-catalog-recovery.js"),
    Path("_internal/backend/app/skill_cards.py"),
    *(Path("_internal/backend/app/skills") / slug / "SKILL.md" for slug in (
        "product-help", "product-status", "library-search", "note-qa",
        "note-summary", "note-outline", "study-quiz", "general-chat",
    )),
    Path("_internal/web/reading-desk.webp"),
    Path("_internal/web/desk-home.js"),
    Path("_internal/web/paste-material.js"),
    Path("_internal/web/reader-actions.js"),
    Path("_internal/web/reader-find.js"),
    Path("_internal/web/passage-search.js"),
    Path("_internal/web/extension-pairing.js"),
    Path("_internal/web/task-space.js"),
    Path("_internal/web/skill-shelf.js"),
    Path("_internal/web/personal-skills.js"),
    Path("_internal/web/sample-lesson.js"),
    Path("_internal/web/samples/microclimate.mp4"),
    Path("_internal/web/samples/microclimate.vtt"),
    Path("_internal/web/desk-product.js"),
    Path("_internal/web/desk-settings.js"),
    Path("_internal/web/desk-interactions.js"),
    Path("_internal/web/desk-layout.js"),
    Path("_internal/web/desk-chat-stream.js"),
    Path("_internal/web/desk-progress.js"),
    Path("_internal/web/desk-events.js"),
    Path("_internal/web/reader-progress.js"),
    Path("_internal/web/desk-connections.js"),
    Path("_internal/web/desk-drafts.js"),
    Path("_internal/web/desk-summary-versions.js"),
    Path("_internal/web/desk-profile.js"),
    Path("_internal/web/source-video.js"),
    Path("_internal/web/claim-timeline.js"),
    Path("_internal/web/markdown.js"),

}
GPL_LICENSE_PATH = Path("third_party/licenses/GPL-3.0.txt")
FFMPEG_SOURCE_PATH = Path("third_party/FFMPEG_SOURCE.md")


PDFIUM_LICENSES = Path("third_party/licenses/pypdfium2")


def pdf_release_errors(root: Path, files: list[Path]) -> list[str]:
    expected = Path(__file__).resolve().parents[1] / PDFIUM_LICENSES
    notices = [path for path in expected.rglob("*") if path.is_file()]
    errors = [] if len(notices) == 37 else ["Incomplete PDFium license inventory"]
    for notice in notices:
        target = PDFIUM_LICENSES / notice.relative_to(expected)
        distributed = root / target
        if not distributed.is_file() or distributed.read_bytes() != notice.read_bytes():
            errors.append(f"Missing or altered PDFium notice: {target.as_posix()}")
    for path in files:
        relative = path.relative_to(root)
        names = [part.casefold() for part in relative.parts]
        if (any(part in {"fitz", "pymupdf", "pymupdfb"} or part.startswith(("pymupdf-", "pymupdfb-", "fitz-"))
                for part in names) or path.name.casefold().startswith(("mupdfcpp", "libmupdf", "_mupdf", "mupdf."))):
            errors.append(f"Legacy PDF renderer in release: {relative.as_posix()}")
    return errors


def verify_installed_payload(root: Path, portable: Path) -> int:
    """Compare a pristine installation to its sibling ZIP before first launch."""
    if (root / "data").exists() or (root / "learnnote-config.json").exists():
        raise ValueError("Expected a fresh installation without a user profile")
    if root.is_symlink() or root.resolve() != root.absolute():
        raise ValueError("Expected a plain installation directory")
    expected = {}
    with zipfile.ZipFile(portable) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            name = member.filename.replace("\\", "/")
            if name in expected or name.split("/")[0].lower() == "data":
                raise ValueError("Duplicate entry or user data in the portable package")
            # Never derive a filesystem path from a ZIP entry.
            with archive.open(member) as stream:
                expected[name] = hashlib.file_digest(stream, "sha256").digest()
    if "LearnNote.exe" not in expected:
        raise ValueError("Portable package missing LearnNote.exe")
    ignored = {"unins000.exe", "unins000.dat", "unins000.msg"}
    checked = 0
    for item in root.rglob("*"):
        if item.is_symlink() or getattr(item, "is_junction", lambda: False)():
            raise ValueError("Linked entry in the installed release")
        if item.is_dir():
            continue
        name = item.relative_to(root).as_posix()
        if name in ignored:
            continue
        if name not in expected:
            raise ValueError(f"Unexpected installed file: {name}")
        with item.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").digest() != expected.pop(name):
                raise ValueError(f"Installed content differs: {name}")
        checked += 1
    if expected:
        raise ValueError(f"Missing installed file: {min(expected)}")
    return checked


def audit_release_tree(root: Path) -> dict:
    root = root.resolve()
    files = [path for path in root.rglob("*") if path.is_file()]
    forbidden = sorted(
        str(path.relative_to(root))
        for path in files
        if FORBIDDEN_PARTS.intersection(path.relative_to(root).parts)
    )
    extension = root / "extension"
    extension_files = {path.name for path in extension.iterdir() if path.is_file()} if extension.is_dir() else set()
    missing_extension = sorted(REQUIRED_EXTENSION_FILES - extension_files)
    unexpected_extension = sorted(extension_files - REQUIRED_EXTENSION_FILES)
    icon_dir = extension / "icons"
    extension_icons = {path.name for path in icon_dir.iterdir() if path.is_file()} if icon_dir.is_dir() else set()
    missing_extension_icons = sorted(REQUIRED_EXTENSION_ICONS - extension_icons)
    root_files = {path.name for path in root.iterdir() if path.is_file()}
    missing_root = sorted(REQUIRED_ROOT_FILES - root_files)
    missing_bundled = sorted(path.as_posix() for path in REQUIRED_BUNDLED_FILES if not (root / path).is_file())
    legacy_ui = [str(path.relative_to(root)) for path in files if path.parent == root / "_internal/web" and path.name in {'model-setup.js', 'experience.css', 'editorial.js', 'product.css', 'app.js', 'personal-notes.js', 'learning.js', 'styles.css', 'classic-workbench-overrides.css', 'platform-signals.js', 'visual-window-evidence.js', 'visual-study.js', 'classic-workbench.css', 'classic-interactions.css', 'classic-study.css', 'courses.js', 'workspace.css', 'editorial.css', 'i18n.js', 'task-links.js', 'task-format.js', 'task-display.js', 'task-list.js', 'classic.html', 'mature.css'}]
    license_errors: list[str] = pdf_release_errors(root, files)
    ffmpeg_builds: list[dict] = []
    for executable in files:
        if not executable.name.lower().startswith("ffmpeg") or executable.suffix.lower() != ".exe":
            continue
        process = subprocess.run(
            [str(executable), "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
        output = f"{process.stdout}\n{process.stderr}"
        is_gpl = "--enable-gpl" in output
        is_nonfree = "--enable-nonfree" in output
        ffmpeg_builds.append(
            {
                "path": str(executable.relative_to(root)),
                "version": output.splitlines()[0].strip() if output.splitlines() else "",
                "gpl": is_gpl,
                "nonfree": is_nonfree,
            }
        )
        if process.returncode != 0:
            license_errors.append(f"Unable to inspect bundled FFmpeg: {executable.relative_to(root)}")
        if is_nonfree:
            license_errors.append(f"Bundled FFmpeg is non-redistributable: {executable.relative_to(root)}")
        if is_gpl:
            if not (root / GPL_LICENSE_PATH).is_file():
                license_errors.append(f"GPL FFmpeg requires {GPL_LICENSE_PATH.as_posix()}")
            if not (root / FFMPEG_SOURCE_PATH).is_file():
                license_errors.append(f"GPL FFmpeg requires {FFMPEG_SOURCE_PATH.as_posix()}")
    return {
        "root": str(root),
        "file_count": len(files),
        "forbidden": forbidden,
        "missing_extension": missing_extension,
        "unexpected_extension": unexpected_extension,
        "missing_extension_icons": missing_extension_icons,
        "missing_root": missing_root,
        "missing_bundled": missing_bundled,
        "legacy_ui": legacy_ui,
        "ffmpeg_builds": ffmpeg_builds,
        "license_errors": license_errors,
        "passed": (
            root.is_dir()
            and not legacy_ui
            and not forbidden
            and not missing_extension
            and not unexpected_extension
            and not missing_extension_icons
            and not missing_root
            and not missing_bundled
            and not license_errors
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Reject development-only files from a LearnNote release tree.")
    parser.add_argument("root", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--portable", type=Path, help="Require a fresh install to match this portable ZIP.")
    args = parser.parse_args()
    if args.portable:
        count = verify_installed_payload(args.root, args.portable)
        print(f"Installed payload matches all {count} files in the portable ZIP.")
    result = audit_release_tree(args.root)
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
