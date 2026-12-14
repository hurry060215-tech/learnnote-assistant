"""Compare full claim maps on one user-selected VTT. No provider calls or downloads."""
import argparse
import ctypes as c
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
import types
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
BASELINE = "04f6cc12acad4597fa5a2b27f2758ce75ace686e"
sys.path.insert(0, str(ROOT / "backend"))

def original():
    source = subprocess.check_output(["git", "show", BASELINE + ":backend/app/claims.py"], cwd=ROOT)
    module = types.ModuleType("app.claims_benchmark_baseline")
    module.__package__ = "app"
    exec(compile(source, "<original claims.py>", "exec"), module.__dict__)
    return module.build_claim_evidence_map


def probes(transcript, count):
    segments = transcript.segments
    if not segments or count < 1:
        raise ValueError("Supply a nonempty transcript and at least one probe")
    lines = []
    for i in range(count):
        cue = segments[i * (len(segments) - 1) // max(1, count - 1)]
        text = " ".join(cue.text.split()).rstrip(".!?。！？")
        prefix = ("", "Read the source for ", "Evidence may explain ")[i % 3]
        at = int(cue.start)
        stamp = f"[{at // 60:02}:{at % 60:02}] " if i % 4 == 0 else ""
        lines.append(stamp + prefix + text + ".")
    return "\n\n".join(lines)


def stress_transcript(mode):
    from app.models import TranscriptResult, TranscriptSegment

    texts = ("Café 量纲保持 m²，符号 A_2 与 αβ 不可互换。",
             "Cafe\u0301 量纲保持 m²，符号 A_2 与 αβ 不可互换。",
             "仪器 👩‍🔬 给出全角读数１２，记作 x_2。",
             "同一实验🧪保留使用条件，零值也计入样本。")
    segments = []
    for i in range(4096):
        text = texts[i % len(texts)]
        if mode == "unique":
            text = f"reading_{i} bin_{i} qev{i} local_{i} " + text
        segments.append(TranscriptSegment(start=i*2.5, end=(i+1)*2.5, text=text))
    return TranscriptResult(segments=segments)


class Entry(c.Structure):
    _fields_ = [("text", c.c_char_p), ("length", c.c_size_t), ("start", c.c_double),
                ("end", c.c_double), ("timed", c.c_uint8)]


class Interval(c.Structure):
    _fields_ = [("start", c.c_double), ("end", c.c_double)]


class Query(c.Structure):
    _fields_ = [("text", c.c_char_p), ("length", c.c_size_t), ("ranges", c.POINTER(Interval)), ("count", c.c_size_t)]


def rust_matcher(path):
    from app import claims

    rank = c.CDLL(str(path.resolve())).rank
    rank.argtypes = [c.POINTER(Entry), c.c_size_t, c.POINTER(Query), c.c_size_t, c.POINTER(c.c_uint32)]
    rank.restype = None

    def match(evidence, spans):
        if not spans:
            return
        entries = (Entry * len(evidence))()
        needles = [claims._quotation_text(span[0], claim=True) for span in spans]
        quotes = {value: [] for value in needles if len(value) >= 4}
        for i, item in enumerate(evidence):
            raw = item["text"].encode()
            entries[i] = Entry(raw, len(raw), item["start"], item["end"], item["kind"] != "document")
            matching = quotes.get(claims._quotation_text(item["text"]))
            if matching is not None:
                matching.append(item)
        queries = (Query * len(spans))()
        ranges = []
        for i, (text, _, _) in enumerate(spans):
            raw = text.encode()
            times = claims._ranges(text)
            intervals = (Interval * len(times))(*(Interval(lo, hi) for lo, hi in times))
            queries[i] = Query(raw, len(raw), intervals, len(times))
            ranges.append(times)
        ranked = (c.c_uint32 * (len(spans) * 8))()
        rank(entries, len(evidence), queries, len(spans), ranked)
        for i, (text, start, end) in enumerate(spans):
            exact = quotes.get(needles[i], ())
            ids = [evidence[j]["evidence_id"] for j in ranked[8*i:8*i+8] if j != 0xFFFFFFFF]
            yield text, start, end, ranges[i], exact, ids
    return match


def route_runner(markdown, transcript):
    from fastapi.testclient import TestClient
    from app import claims, storage
    from app.main import app

    with patch.object(storage, "new_task_id", return_value="b001ca1c0001"):
        task = storage.create_task("local", "Lecture")
    folder = storage.task_dir(task.id)
    note_file, transcript_file = folder / "note.md", folder / "transcript.json"
    note_file.write_bytes(markdown.encode())
    transcript_file.write_bytes(transcript.model_dump_json().encode())
    storage.update_task(task.id, note_path=str(note_file), transcript_path=str(transcript_file))
    client = TestClient(app)

    def call(fn):
        with patch.object(claims, "build_claim_evidence_map", fn):
            response = client.get(f"/api/tasks/{task.id}/claims?rebuild=true")
            response.raise_for_status()
            return response.json()
    return call


def main():
    from app import claims
    from app.transcriber import transcript_from_subtitle

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vtt", type=Path, nargs="?")
    parser.add_argument("--stress", choices=("dense", "unique"), help="Generated 4,096-cue Unicode stress case")
    parser.add_argument("--rust-library", type=Path)
    note_args = parser.add_mutually_exclusive_group()
    note_args.add_argument("--note", type=Path, help="Use the UTF-8 text of an existing note")
    note_args.add_argument("--probes", type=int, default=48)
    parser.add_argument("--runs", type=int, default=15)
    parser.add_argument("--memory", action="store_true", help="Measure Python allocations separately from timing")
    parser.add_argument("--route", action="store_true", help="Time the in-process FastAPI endpoint with on-disk inputs")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    if bool(args.vtt) == bool(args.stress):
        parser.error("Supply a VTT file or one --stress case")
    transcript = stress_transcript(args.stress) if args.stress else transcript_from_subtitle(args.vtt)
    markdown = args.note.read_text("utf-8") if args.note else probes(transcript, args.probes)
    inputs = ("bench", "Lecture", markdown, transcript)
    indexed = claims.build_claim_evidence_map
    functions = {"original": original(), "indexed": indexed}
    if args.rust_library:
        match = rust_matcher(args.rust_library)

        def native(*params):
            with patch.object(claims, "_match_claims", match):
                return indexed(*params)
        functions["Rust prototype"] = native

    run = route_runner(markdown, transcript) if args.route else lambda fn: fn(*inputs)
    reference = run(functions["original"])
    for candidate in functions.values():
        assert run(candidate) == reference
    timings = {name: [] for name in functions}
    order = list(functions)
    randomizer = random.Random(20261214)
    for _ in range(args.runs):
        randomizer.shuffle(order)
        for name in order:
            start = time.perf_counter_ns()
            result = run(functions[name])
            timings[name].append((time.perf_counter_ns() - start) / 1_000_000)
            if result != reference:
                raise AssertionError(f"Different claim map from {name}")
            del result
    peak_kib = {}
    if args.memory:
        for name in ("original", "indexed"):
            tracemalloc.start()
            result = run(functions[name])
            peak_kib[name] = round(tracemalloc.get_traced_memory()[1] / 1024, 1)
            tracemalloc.stop()
            del result
    print(json.dumps({
        "python": platform.python_version(), "platform": platform.platform(), "runs": args.runs, "route": args.route,
        "source": args.vtt.name if args.vtt else args.stress,
        "source_sha256": hashlib.sha256(args.vtt.read_bytes()).hexdigest() if args.vtt else None,
        "note_sha256": hashlib.sha256(markdown.encode()).hexdigest(),
        "duration_seconds": transcript.segments[-1].end, "cues": len(transcript.segments),
        "claims": len(reference["claims"]),
        "output_sha256": hashlib.sha256(json.dumps(reference, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "python_peak_kib": peak_kib,
        "milliseconds": {k: {"median": round(statistics.median(v), 3),
                             "p95": round(sorted(v)[math.ceil(len(v)*.95)-1], 3)}
                         for k, v in timings.items()}
    }, indent=2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="learnnote-claim-benchmark-") as temporary:
        os.environ["LEARNNOTE_DATA_DIR"] = temporary
        main()
