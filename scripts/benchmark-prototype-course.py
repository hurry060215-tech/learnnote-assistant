"""Measure the shipped Chinese course on local ASR and real video-frame OCR."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
import unicodedata
import wave

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "docs/prototypes/samples"
MODEL_REVISION = "d90ca5fe260221311c53c58e660288d3deb8d356"
MODEL_DIGESTS = {
    "model.bin": "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1",
    "config.json": "a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}
FRAME_TIMES = (44.5, 65.5, 86.5, 134.5)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def character_stream(segments):
    chars, owners = [], []
    for index, segment in enumerate(segments):
        # Keep letters, numbers and combining marks. In particular, do not
        # silently convert traditional/simplified Chinese or spoken numerals.
        for char in unicodedata.normalize("NFC", segment.text).casefold():
            if unicodedata.category(char)[0] in {"L", "M", "N"}:
                chars.append(char)
                owners.append(index)
    return "".join(chars), owners


def score(reference, hypothesis):
    """Unit-cost Levenshtein edits and cue attribution for exactly matching characters."""
    gold, ref_owner = character_stream(reference)
    predicted, hyp_owner = character_stream(hypothesis)
    if not gold:
        raise ValueError("Empty reference captions")
    n, m = len(gold), len(predicted)
    steps = [bytearray([2] * (m + 1))]
    previous = list(range(m + 1))
    for i, ref in enumerate(gold, 1):
        row = [i]
        moves = bytearray([1])
        for j, hyp in enumerate(predicted, 1):
            costs = (previous[j - 1] + (ref != hyp), previous[j] + 1, row[j - 1] + 1)
            best = min(costs)
            row.append(best)
            moves.append(costs.index(best))  # Deterministic tie order: diagonal, delete, insert.
        steps.append(moves)
        previous = row

    matches = [[] for _ in reference]
    edits = Counter()
    i, j = n, m
    while i or j:
        move = steps[i][j]
        if move == 0:
            i -= 1
            j -= 1
            if gold[i] == predicted[j]:
                matches[ref_owner[i]].append(hyp_owner[j])
            else:
                edits["substitutions"] += 1
        elif move == 1:
            i -= 1
            edits["deletions"] += 1
        else:
            j -= 1
            edits["insertions"] += 1

    cues = []
    inside = 0
    for cue, matched in zip(reference, matches):
        start = hypothesis[min(matched)].start if matched else None
        same_cue = sum(cue.start <= (hypothesis[k].start + hypothesis[k].end) / 2 < cue.end for k in matched)
        inside += same_cue
        cues.append({"cue_start": cue.start, "cue_end": cue.end, "matching_characters": len(matched),
                     "character_segment_midpoints_inside_cue": same_cue, "first_matching_segment_start": start,
                     "start_abs_error_seconds": round(abs(start - cue.start), 3) if start is not None else None})
    matched_count = sum(len(items) for items in matches)
    errors = [row["start_abs_error_seconds"] for row in cues if row["start_abs_error_seconds"] is not None]
    return {"reference_characters": n, "hypothesis_characters": m, "edit_distance": sum(edits.values()),
            "edits": {key: edits[key] for key in ("substitutions", "deletions", "insertions")},
            "character_error_rate": round(sum(edits.values()) / n, 4),
            "exactly_matched_characters": matched_count, "segment_midpoints_inside_cue": inside,
            "matched_midpoint_rate": round(inside / matched_count, 4) if matched_count else None,
            "median_cue_start_error_seconds": statistics.median(errors) if errors else None, "cues": cues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True, help="Existing verified Systran/faster-whisper-tiny directory")
    parser.add_argument("--output-dir", type=Path, required=True, help="Fresh directory for waveform, raw frames and report")
    args = parser.parse_args()
    for filename, expected in MODEL_DIGESTS.items():
        if digest(args.model_dir / filename) != expected:
            raise ValueError("Wrong model file: " + filename)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)

    sys.path.insert(0, str(ROOT / "backend"))
    from app.config import DEFAULT_WHISPER_COMPUTE_TYPE, DEFAULT_WHISPER_DEVICE
    from app.local_ocr import recognize_frames
    from app.media import extract_audio
    from app.models import FrameSample
    from app.resource_monitor import ResourceMonitor
    from app.runtime import ffmpeg_bin, hidden_subprocess_kwargs
    from app.transcriber import transcribe_audio, transcript_from_subtitle

    clip, vtt = SAMPLES / "microclimate.mp4", SAMPLES / "microclimate.vtt"
    reference = transcript_from_subtitle(vtt).segments
    if len(reference) != 8:
        raise ValueError("The reference must contain all eight course cues")
    recording = output / "microclimate.wav"
    extract_start = time.perf_counter()
    extract_audio(clip, recording)
    extract_seconds = time.perf_counter() - extract_start
    with wave.open(str(recording), "rb") as wav:
        duration = wav.getnframes() / wav.getframerate()
    first_result = []
    start = time.perf_counter()

    def progress(seconds, phase):
        if not first_result and phase == "transcribing" and seconds > 0:
            first_result.append(time.perf_counter() - start)

    monitor = ResourceMonitor(output).start()
    try:
        transcript = transcribe_audio(recording, str(args.model_dir.resolve()), progress_callback=progress)
    finally:
        observed = monitor.stop().as_dict()
    elapsed = time.perf_counter() - start
    if transcript.source != "faster-whisper" or not transcript.segments:
        raise RuntimeError("Local ASR did not return speech segments: " + transcript.warning)
    frame_start = time.perf_counter()
    samples = []
    for timestamp in FRAME_TIMES:
        path = output / f"frame-{timestamp:g}.png"
        subprocess.run([ffmpeg_bin(), "-v", "error", "-ss", str(timestamp), "-i", str(clip),
                        "-map", "0:v:0", "-frames:v", "1", str(path)], check=True, **hidden_subprocess_kwargs())
        samples.append(FrameSample(path=str(path), timestamp=timestamp))
    frame_seconds = time.perf_counter() - frame_start
    ocr_start = time.perf_counter()
    ocr = recognize_frames(samples, limit=len(samples), cache_dir=output / "ocr-cache")
    ocr_seconds = time.perf_counter() - ocr_start
    if ocr["status"] != "ready" or len(ocr["frames"]) != len(samples) or ocr["cache_hits"]:
        raise RuntimeError("Expected fresh OCR output for each real frame")
    report = {"schema_version": 1, "media_sha256": digest(clip), "vtt_sha256": digest(vtt),
              "reference": "Original authored Mandarin TTS script in eight slide-timed cues; not word-level annotations",
              "model": "Systran/faster-whisper-tiny", "model_revision": MODEL_REVISION,
              "model_bin_sha256": MODEL_DIGESTS["model.bin"], "platform": platform.platform(),
              "runtime": {p: version(p) for p in ("faster-whisper", "ctranslate2", "av", "onnxruntime", "rapidocr-onnxruntime")},
              "device": DEFAULT_WHISPER_DEVICE, "compute_type": DEFAULT_WHISPER_COMPUTE_TYPE, "language": transcript.language,
              "duration_seconds": round(duration, 3), "audio_extraction_seconds": round(extract_seconds, 3),
              "first_asr_segment_seconds": round(first_result[0], 3) if first_result else None,
              "asr_seconds": round(elapsed, 3), "rtf_elapsed_over_audio": round(elapsed / duration, 4),
              "speed_audio_over_elapsed": round(duration / elapsed, 2), "process_resources": observed,
              "asr_segments": [s.model_dump(mode="json") for s in transcript.segments],
              "caption_alignment": score(reference, transcript.segments),
              "frame_extraction_seconds": round(frame_seconds, 3), "ocr_seconds": round(ocr_seconds, 3),
              "ocr_frames": ocr["frames"], "remote_model_calls": 0}
    (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Wrote", output / "report.json")


if __name__ == "__main__":
    main()
