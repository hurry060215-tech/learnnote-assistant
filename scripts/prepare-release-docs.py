"""Stage the current desktop release's help and unmodified legal notices."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/hurry060215-tech/learnnote-assistant"
LEGAL = ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md")
GUIDES = (
    "README.md", "SUPPORT.md", "SECURITY.md", "PRIVACY.md", "docs/EXTENSION_CONNECTION.md", "docs/BROWSER_PAIRING.md",
    "docs/LOCAL_SUPPORT_DATA_DICTIONARY.md", "docs/native-assistant-runs.md",
    "docs/native-assistant-operations.md", "docs/reading-settings-api.md",
)
VERSION = re.compile(r"\d+\.\d+\.\d+")
LINK = re.compile(r'(\]\(|\bsrc(?:set)?=")([^)\n"]+)([)"])')
SHA256 = re.compile("[a-f0-9]{64}")
GENERATED = "// Generated from retired-install-files.json for one staged LearnNote tree."
RETIRED_PATH = re.compile(
    r"_internal/(?:pymupdf|imageio_ffmpeg(?:-0\.8\.1\.dist-info)?|av\.libs|psutil)/[A-Za-z0-9_+./-]+"
    r"|_internal/(?:httpcore2-2\.16\.2|httpx2-2\.16\.2|markdown_it_py-4\.3\.0|"
    r"opentelemetry_api-1\.45\.2|tqdm-4\.70\.1)\.dist-info/"
    r"(?:INSTALLER|METADATA|RECORD|REQUESTED|WHEEL|entry_points\.txt|top_level\.txt|"
    r"licenses/(?:LICENCE|LICENSE|LICENSE\.markdown-it|LICENSE\.md))"
    r"|_internal/api-ms-win-crt-multibyte-l1-1-0\.dll"
    r"|_internal/cv2/opencv_videoio_ffmpeg510_64\.dll"
    r"|extension/(?:HELP\.(?:en|zh-CN)\.md|PERMISSION_JUSTIFICATION\.md|STORE_LISTING\.md"
    r"|store-assets/[A-Za-z0-9_+./-]+)"
)


def _validate_path(path: Path) -> None:
    if any(p.is_symlink() or getattr(p, "is_junction", lambda: False)() for p in (path, *path.parents)):
        raise ValueError(f"Linked release destination: {path}")


def _write(path: Path, content: bytes) -> None:
    _validate_path(path)
    if path.exists() and path.read_bytes() == content:
        return
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError(f"Unsafe release destination: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _versions():
    notes = json.loads((ROOT / "web/release-notes.json").read_text(encoding="utf-8"))
    version = notes["current"]
    extension = json.loads((ROOT / "extension/manifest.json").read_text(encoding="utf-8"))["version"]
    if (not VERSION.fullmatch(version) or not VERSION.fullmatch(extension)
            or notes["component_versions"]["client"] != version
            or notes["component_versions"]["extension"] != extension):
        raise ValueError("Release and extension versions disagree")
    return version, extension


def _readme(source: str, target: Path, platform: str, client: str, extension: str) -> str:
    def replace(match):
        left, url, right = match.groups()
        link = urlsplit(url)
        if url.startswith(REPOSITORY + "/releases/download/") or url.startswith(REPOSITORY + "/archive/refs/tags/"):
            # Published site links stay pinned during a build. The bundled
            # README instead describes the package its reader just opened.
            url = re.sub(r"/v\d+\.\d+\.\d+(?=/|\.zip$)", f"/v{client}", url)
            url = re.sub(r"Extension-v\d+\.\d+\.\d+\.zip$", f"Extension-v{extension}.zip", url)
        elif not link.scheme and link.path:
            path = posixpath.normpath(link.path)
            if path.startswith(("/", "../")) or "\\" in path or not (ROOT / path).exists():
                raise ValueError(f"Unresolved reference from README.md: {url}")
            if path.startswith("site/assets/") and left != "](":
                _write(target / path, (ROOT / path).read_bytes())
            elif path not in (*GUIDES, *LEGAL) and not path.startswith("third_party/"):
                url = f"{REPOSITORY}/blob/v{client}/{path}" + (f"#{link.fragment}" if link.fragment else "")
        return left + url + right

    source = LINK.sub(replace, source)
    opening = ("Windows 安装版请从开始菜单打开 LearnNote。便携版请完整解压到非系统盘，双击本目录的 "
                   "`LearnNote.exe`。" if platform == "windows" else
                   "在访达中打开 `LearnNote.app`。使用应用时请保持窗口打开。")
    first, separator, body = source.partition("\n")
    if not separator or not first.startswith("# LearnNote"):
        raise ValueError("Unexpected README heading")
    body = body.replace("[本版体验与验收]", "[体验验收记录]").replace("[上一版 240 个阅读计时样本]", "[历史阅读计时样本]")
    return f"# LearnNote {client}\n\n{opening}\n\n需要连接浏览器时，可加载随附的扩展 {extension}。[安装与连接](docs/EXTENSION_CONNECTION.md)\n{body}"


def _release_notes(root: Path, client: str) -> Path:
    path = root / "_internal/web/release-notes.json"
    _validate_path(path)
    if (not (root / "LearnNote.exe").is_file()
            or json.loads(path.read_text(encoding="utf-8"))["current"] != client):
        raise ValueError("Windows executable or current release metadata missing")
    return path


def _installer_include(target: Path, output: Path, client: str) -> int:
    """Compile only known hashes for files absent from the incoming package.

    The inventory covers the common retired files in the immutable 0.2.23–25
    Windows ZIPs, plus extension review files in the corresponding Git trees.
    Both Git LF and Windows CRLF variants are listed for those text files.
    The 0.2.26 identity also covers later upgrades from a client that may
    have retained old metadata when installed over one of these packages.
    """
    if output.suffix != ".iss" or output.resolve().is_relative_to(target.resolve()):
        raise ValueError("Installer include must be outside the application directory")
    if output.exists() and not output.read_text(encoding="utf-8").startswith(GENERATED):
        raise ValueError("Refusing to replace an unrelated script")
    notes = _release_notes(target, client)
    published = json.loads((ROOT / "scripts/retired-install-files.json").read_text(encoding="utf-8"))
    current = tuple(map(int, client.split(".")))
    lines = [GENERATED, "function KnownEarlierRelease(const Digest: String): Boolean;", "begin", "  Result := False;"]
    for version, entry in published["releases"].items():
        digest = entry["executable"]
        if not SHA256.fullmatch(digest) or not SHA256.fullmatch(entry["portable_zip"]):
            raise ValueError("Invalid previous release identity")
        if tuple(map(int, version.split("."))) < current:
            lines.append(f"  if CompareText(Digest, '{digest}') = 0 then Result := True;")
    lines.extend(["end;", "", "procedure RetireKnownFiles;", "begin",
                  f"  if CompareText('{{#MyAppVersion}}', '{client}') <> 0 then Exit;",
                  r"  if not MatchesKnownFile('_internal\web\release-notes.json', '"
                  + hashlib.sha256(notes.read_bytes()).hexdigest() + "') then Exit;"])
    count = 0
    empty_candidates: set[PurePosixPath] = set()
    for relative, digests in published["files"].items():
        if (not RETIRED_PATH.fullmatch(relative)
                or ".." in relative or str(PurePosixPath(relative)) != relative):
            raise ValueError(f"Unsafe retirement path: {relative}")
        candidate = target / relative
        _validate_path(candidate)
        if candidate.exists():
            continue
        if not isinstance(digests, list) or not digests:
            raise ValueError("Missing retirement identity")
        for digest in digests:
            if not SHA256.fullmatch(digest):
                raise ValueError("Invalid retirement identity")
            windows_name = relative.replace("/", "\\")
            lines.append(f"  RetireKnownFile('{windows_name}', '{digest}');")
        count += 1
        # Derive parent paths exclusively from validated file entries. No
        # directory walk on the user's computer, even for nested licenses.
        for parent in PurePosixPath(relative).parents:
            if len(parent.parts) < 2 or parent.as_posix() == "_internal/cv2" or (target / parent).exists():
                break
            empty_candidates.add(parent)
    for parent in sorted(empty_candidates, key=lambda value: (-len(value.parts), value.as_posix())):
        name = parent.as_posix().replace("/", "\\")
        lines.append(f"  RetireEmptyDirectory('{name}');")
    _write(output, ("\n".join([*lines, "end;", ""])).encode("ascii"))
    return count


def prepare(target: Path, *, platform: str = "windows", installer_include: Path | None = None):
    target = target.absolute()
    _validate_path(target)
    if (target.resolve() == ROOT or target == target.parent or platform not in {"windows", "macos"}
            or (target / "data").exists() or (target / "learnnote-config.json").exists()
            or any(target.glob("unins*.exe"))):
        raise ValueError("Expected a staged Windows or macOS app directory")
    client, extension = _versions()
    for name in (*LEGAL, *GUIDES[1:]):
        _write(target / name, (ROOT / name).read_bytes())
    notice_count = 0
    for path in sorted((ROOT / "third_party").rglob("*")):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Linked notice: {path}")
        if path.is_file():
            out = target / path.relative_to(ROOT)
            _validate_path(out)
            if out.exists() and out.read_bytes() != path.read_bytes():
                raise ValueError(f"Conflicting staged notice: {out.name}")
            _write(out, path.read_bytes())
            notice_count += 1
    if not notice_count:
        raise ValueError("No third-party notices found")
    text = _readme((ROOT / "README.md").read_text(encoding="utf-8"), target, platform, client, extension)
    _write(target / "README.md", text.encode("utf-8"))
    for name in (*GUIDES, "THIRD_PARTY_NOTICES.md"):
        for _, value, _ in LINK.findall((target / name).read_text(encoding="utf-8")):
            link = urlsplit(value)
            if not link.scheme and link.path:
                actual = ((target / name).parent / link.path).resolve()
                if not actual.is_relative_to(target.resolve()) or not actual.exists():
                    raise ValueError(f"Missing bundled link in {name}: {value}")
    retired = _installer_include(target, installer_include, client) if installer_include else 0
    return {"platform": platform, "version": client, "extension": extension, "third_party_files": notice_count,
            "retirement_candidates": retired}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("--platform", choices=("windows", "macos"), default="windows")
    parser.add_argument("--installer-include", type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.target, platform=args.platform, installer_include=args.installer_include)))
