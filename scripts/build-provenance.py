"""Emit an installed-dependency SBOM and resolved versions for release audit."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import subprocess
from urllib.parse import quote


def build_inventory(staged: Path):
    components, requirements = [], []
    for distribution in sorted(importlib.metadata.distributions(), key=lambda d: (d.metadata.get("Name") or "").lower()):
        name = re.sub(r"[-_.]+", "-", distribution.metadata.get("Name") or "unknown").lower()
        version = distribution.version
        components.append({"type": "library", "name": name, "version": version,
                           "purl": f"pkg:pypi/{quote(name)}@{quote(version)}",
                           "properties": [{"name": "learnnote:scope", "value": "python-build-environment"}]})
        requirements.append(f"{name}=={version}")
    # Never infer the shipped runtime from an optional tool on the build host.
    media = staged / "third_party" / "media"
    runtime = json.loads((media / "runtime.json").read_text(encoding="utf-8"))
    expected = {"ffmpeg.exe", "ffprobe.exe", "avcodec-62.dll", "avformat-62.dll", "avutil-60.dll",
                "avdevice-62.dll", "avfilter-11.dll", "swscale-9.dll", "swresample-6.dll"}
    if set(runtime) != expected:
        raise ValueError("Invalid staged runtime inventory")
    sources = json.loads((media / "build" / "sources.json").read_text(encoding="utf-8"))
    pinned = Path(__file__).parent / "media-runtime/sources.json"
    if sources != json.loads(pinned.read_text(encoding="utf8")):
        raise ValueError("Media source manifests disagree")
    for folder, records, scope in (
        (staged / "_internal", runtime, "bundled-windows-runtime"),
        (media / "sources", {k: v["sha256"] for k, v in sources.items()}, "bundled-source"),
    ):
        for name, expected_hash in sorted(records.items()):
            with (folder / name).open("rb") as handle:
                value = hashlib.file_digest(handle, "sha256").hexdigest()
            if value != expected_hash:
                raise ValueError(f"Staged file changed: {name}")
            components.append({"type": "file", "name": name, "hashes": [{"alg": "SHA-256", "content": value}],
                               "properties": [{"name": "learnnote:scope", "value": scope}]})
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1, "components": components}, requirements


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("."))
    parser.add_argument("--staged", type=Path, default=Path("dist/LearnNote"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    def git(*arguments):
        return subprocess.check_output(["git", *arguments], cwd=root, text=True, encoding="utf-8").strip()
    source = {"schema_version": 1, "commit": git("rev-parse", "HEAD"), "commit_time": git("show", "-s", "--format=%cI", "HEAD"), "dirty": bool(git("status", "--porcelain")), "python": platform.python_version(), "platform": platform.system(), "scope": "Python build environment and staged Windows media binaries and source archives"}
    sbom, requirements = build_inventory(args.staged)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, value in (("LearnNote-SBOM.json", sbom), ("LearnNote-Build-Source.json", source)):
        (args.output_dir / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "LearnNote-Resolved-Requirements.txt").write_text("\n".join(requirements) + "\n", encoding="utf-8")
    print(json.dumps({"components": len(sbom["components"]), "commit": source["commit"], "dirty": source["dirty"]}))


if __name__ == "__main__":
    main()
