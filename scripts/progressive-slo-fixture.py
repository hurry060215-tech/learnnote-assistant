"""Isolated real API/queue/SSE fixture; complete reference captions, held summary.

Only the final summary adapter and model-readiness checks are substituted. The
normal persisted task admission, workers, drafts, cancellation and recovery run.
Never import this fixture into a production server or reuse a real data directory.
"""
import argparse
from contextlib import ExitStack
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import sys
import threading
import time
import traceback
from urllib.parse import urlsplit
from unittest.mock import patch

MARKER = {"schema_version": 1, "fixture": "progressive-slo-complete-captions"}


def callback_exception_chain(error):
    """Synthetic fixture evidence only: no messages, source lines, args or locals."""
    result, seen = [], set()
    categories = {"AssertionError", "AttributeError", "FileNotFoundError", "OSError", "PermissionError",
                  "RuntimeError", "TimeoutError", "TypeError", "ValueError", "KeyError", "IndexError"}
    while error is not None and id(error) not in seen and len(result) < 4:
        seen.add(id(error))
        name = type(error).__name__
        frames = []
        for frame, line in traceback.walk_tb(error.__traceback__):
            basename = frame.f_code.co_filename.replace("\\", "/").rsplit("/", 1)[-1]
            function = frame.f_code.co_name
            frames.append({"file": basename if re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", basename) else "<other>",
                           "function": function if re.fullmatch(r"[A-Za-z0-9_<>]{1,120}", function) else "<other>",
                           "line": line})
            if len(frames) > 12:
                frames.pop(0)
        result.append({"category": name if type(error).__module__ == "builtins" and name in categories else "other",
                       "errno": error.errno if isinstance(error, OSError) and type(error.errno) is int else None,
                       "winerror": getattr(error, "winerror", None) if isinstance(error, OSError)
                           and type(getattr(error, "winerror", None)) is int else None,
                       "frames": frames})
        error = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    return result


def configure_fixture(root, data, stack, *, resume=False, contention_diagnostics=False, contention_output=None):
    if data.is_symlink() or not data.is_dir():
        raise ValueError("Fixture data must be an existing non-symlink directory")
    marker = data / "progressive-slo-fixture.json"
    if resume:
        if marker.is_symlink() or not marker.is_file() or json.loads(marker.read_text()) != MARKER:
            raise ValueError("Resume requires this fixture's owned data marker")
    elif any(data.iterdir()):
        raise ValueError("New fixture data directory must be empty")
    else:
        marker.write_text(json.dumps(MARKER), encoding="utf-8")
    for name in list(os.environ):
        if name.startswith(("LEARNNOTE_", "OPENAI_", "AZURE_", "ANTHROPIC_")) or name.upper().endswith("_PROXY"):
            del os.environ[name]
    os.environ.update(LEARNNOTE_DATA_DIR=str(data), LEARNNOTE_DEPLOYMENT_MODE="local", PYTHONUTF8="1",
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", ORT_DISABLE_TELEMETRY="1")
    sys.path[:0] = [str(root), str(root / "backend")]
    spec = importlib.util.spec_from_file_location("offline_slo", root / "scripts/test-backend-offline.py")
    offline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(offline)
    stack.enter_context(offline.offline_network())
    from fastapi import HTTPException
    from app import main, processor, storage, update_service
    import openai
    from app.model_data_consent import model_source_text
    from app.observability import read_task_events
    from app.queue_journal import read_queue_job
    from app.task_artifacts import task_artifact_path
    from app.task_control_state import task_generation

    if not resume:
        update_service.save_preferences({"auto_check": False, "auto_download": False})

    records, titles, startup = {}, {}, {}
    forbidden_path = data / "forbidden-operations.json"
    forbidden = json.loads(forbidden_path.read_text()) if forbidden_path.exists() else []
    diagnostic_path = data / "forbidden-diagnostics.json"
    network_diagnostics = json.loads(diagnostic_path.read_text()) if diagnostic_path.exists() else []
    lock = threading.RLock()

    def register(task_id, *, admission=False):
        task = storage.get_task(task_id)
        if not task.title.startswith("SLO reference "):
            raise HTTPException(409, "Not a reference fixture task")
        with lock:
            record = records.setdefault(task_id, {"gate": threading.Event(), "continuation_calls": 0,
                "waiting": False, "transcript_recorded": None, "admissions": 0})
            titles[task.title] = task_id
            if admission:
                record["gate"].clear()
                record["admissions"] += 1
            return record

    for task in storage.list_tasks_snapshot():
        register(task.id)
    original_schedule = main.schedule_processing
    original_timing = processor.record_stage_duration
    original_recovery = main.recover_processing

    def schedule(background_tasks, function, task_id, *args, **kwargs):
        record = register(task_id, admission=True)
        callback = {"schema_version": 1, "entered": False, "completed": False,
                    "failed": False, "diagnostic_failed": False, "exceptions": []}
        with lock:
            record["callback"] = callback

        def observed(*values, **options):
            with lock:
                callback["entered"] = True
            try:
                result = function(*values, **options)
            except Exception as error:
                with lock:
                    callback["failed"] = True
                # The queue retains the original exception; do not replace it if
                # optional diagnostic formatting itself cannot complete.
                try:
                    evidence = callback_exception_chain(error)
                    with lock:
                        callback["exceptions"] = evidence
                except Exception:
                    with lock:
                        callback["diagnostic_failed"] = True
                raise
            with lock:
                callback["completed"] = True
            return result

        return original_schedule(background_tasks, observed, task_id, *args, **kwargs)

    def timing(task_id, stage, *args, **kwargs):
        result = original_timing(task_id, stage, *args, **kwargs)
        if stage == "transcript":
            record = register(task_id)
            record["transcript_recorded"] = time.monotonic()
            record["transcript_generation"] = task_generation(storage.get_task(task_id))
        return result

    def recover(*args, **kwargs):
        result = original_recovery(*args, **kwargs)
        startup.update(result)
        return result

    def reference_summary(title, transcript, *args, **kwargs):
        task_id = titles[title]
        record = register(task_id)
        record["continuation_calls"] += 1
        record["waiting"] = True
        deadline = time.monotonic() + 90
        try:
            while not record["gate"].wait(.02):
                processor._check_cancel(task_id)
                if time.monotonic() >= deadline:
                    raise TimeoutError("Reference continuation was not released within 90 seconds")
            processor._check_cancel(task_id)
            return "# " + title + "\n\n## Source evidence\n\n" + transcript.segments[0].text, "offline-fixture", "", []
        finally:
            record["waiting"] = False

    def record_forbidden(kind, diagnostic=None):
        with lock:
            forbidden.append(kind)
            forbidden_path.write_text(json.dumps(forbidden), encoding="utf-8")
            if diagnostic and len(network_diagnostics) < 32:
                network_diagnostics.append(diagnostic)
                diagnostic_path.write_text(json.dumps(network_diagnostics), encoding="utf-8")

    def deny(kind):
        def forbidden_call(*args, **kwargs):
            record_forbidden(kind)
            raise AssertionError("Forbidden fixture operation: " + kind)
        return forbidden_call

    def observed_guard(function, transport):
        def guarded(*args, **kwargs):
            try:
                return function(*args, **kwargs)
            except OSError as error:
                if "Offline tests forbid external" in str(error):
                    if transport == "send":
                        parsed = urlsplit(args[1].url)
                        host, endpoint_path = parsed.hostname or "", parsed.path
                    else:
                        target = args[0] if transport == "getaddrinfo" else args[1]
                        host, endpoint_path = (target[0] if isinstance(target, tuple) else target), ""
                    record_forbidden("external_network_blocked", {"transport": transport,
                        "host": str(host)[:253], "path": str(endpoint_path)[:200],
                        "locations": [{"file": Path(frame.filename).name, "function": frame.name, "line": frame.lineno}
                                      for frame in traceback.extract_stack(limit=10)[:-1]]})
                raise
        return guarded

    import requests
    for module, name in ((socket.socket, "connect"), (socket.socket, "connect_ex"),
                         (socket, "getaddrinfo"), (requests.adapters.HTTPAdapter, "send")):
        stack.enter_context(patch.object(module, name, observed_guard(getattr(module, name), name)))

    for module, name, replacement in (
        (main, "schedule_processing", schedule), (main, "recover_processing", recover),
        (main, "require_ready_note_model", lambda options: None),
        (main, "resolve_model_options", lambda options: options),
        (processor, "record_stage_duration", timing),
        (processor, "summarize_with_diagnostics", reference_summary),
        (processor, "MediaDownloader", deny("download")),
        (processor, "prepare_transcript", deny("media_or_asr")),
        (openai, "OpenAI", deny("provider_constructor")),
    ):
        stack.enter_context(patch.object(module, name, replacement))

    def snapshot(task_id):
        record, task = register(task_id), storage.get_task(task_id)
        hashes, source_coverage = {}, {}
        for field in ("transcript_path", "subtitle_path"):
            target = task_artifact_path(task, field)
            if target is not None:
                content = target.read_bytes()
                hashes[field] = hashlib.sha256(content).hexdigest()
                if field == "transcript_path":
                    cues = json.loads(content)["segments"]
                    duration = task.active_video.duration if task.active_video else 0
                    source_coverage = {"duration": duration, "cue_count": len(cues),
                        "first_start": cues[0]["start"] if cues else None, "last_end": cues[-1]["end"] if cues else None,
                        "reference_cues_complete": len(cues) == duration / 30 and all(
                            cue["start"] == index * 30 and cue["end"] == (index + 1) * 30
                            and cue["text"] == f"Reference lesson source statement at {index * 30} seconds."
                            for index, cue in enumerate(cues))}
        draft = storage.task_dir(task_id) / "draft.md"
        if draft.is_file():
            hashes["draft.md"] = hashlib.sha256(draft.read_bytes()).hexdigest()
        missing_sections = object()
        sections_document = storage.read_json(task_id, "draft_sections.json", missing_sections)
        if sections_document is not missing_sections:
            sections = sections_document["sections"]
            source_coverage.update(section_count=len(sections), final_section_end=sections[-1]["end"] if sections else None)
        history = read_task_events(task_id)
        events = [event for event in history if event.get("event") in
                  {"stage_timing", "draft_ready", "pipeline_attempt_started"}]
        state_events = [{key: model_source_text(str(event.get(key, "")))[:500]
                         for key in ("timestamp", "event", "phase", "status", "error_code", "message")}
                        for event in history if event.get("event") in {"task_created", "task_updated"}][-16:]
        return {"task_id": task_id, "status": task.status, "phase": task.phase,
            "created_at": task.created_at, "updated_at": task.updated_at,
            "awaiting_confirmation": task.awaiting_confirmation,
            "error_code": model_source_text(task.error_code)[:120],
            "error_detail": model_source_text(task.error_detail)[:500],
            "message": model_source_text(task.message)[:500], "state_events": state_events,
            "generation": task_generation(task), "hashes": hashes, "source_coverage": source_coverage,
            "continuation_calls": record["continuation_calls"], "waiting": record["waiting"],
            "admissions": record["admissions"], "callback": record.get("callback"),
            "queue": read_queue_job(data, task_id), "stages": events}

    @main.app.get("/_fixture/state")
    def state():
        return {"startup_recovery": startup, "forbidden_attempts": forbidden, "network_diagnostics": network_diagnostics,
                "update_preferences": update_service.get_preferences(), "worker_pid": os.getpid()}

    @main.app.get("/_fixture/tasks/{task_id}")
    def task_state(task_id: str):
        return snapshot(task_id)

    @main.app.post("/_fixture/tasks/{task_id}/visible")
    def visible(task_id: str, generation: str = ""):
        # Actual backend receipt, never browser-derived or backdated. Snapshot and
        # continuation coordination are independent evidence, not receipt latency.
        received = time.monotonic()
        record = register(task_id)
        transcript = record["transcript_recorded"]
        if transcript is None or transcript > received or record.get("transcript_generation") != generation:
            raise HTTPException(409, "Visible acknowledgement requires this generation's transcript")
        state = snapshot(task_id)
        current = storage.get_task(task_id)
        queue = read_queue_job(data, task_id)
        if (not re.fullmatch(r"[a-f0-9]{64}", generation)
                or state["task_id"] != task_id or state["generation"] != generation
                or state["status"] != "running" or current.status != "running"
                or task_generation(current) != generation
                or any(not job or job.get("task_id") != task_id or job.get("generation") != generation
                       or job.get("state") != "running" or job.get("callback_finished") != 0
                       for job in (state["queue"], queue))
                or set(state["hashes"]) != {"transcript_path", "subtitle_path", "draft.md"}
                or not any(event.get("event") == "draft_ready" for event in state["stages"])):
            raise HTTPException(409, "Visible acknowledgement requires the current running published draft")
        completed = time.monotonic()
        return {**state, "after_transcript_visible_ack_seconds": received - transcript,
                "visible_ack_snapshot_seconds": completed - received}

    @main.app.post("/_fixture/tasks/{task_id}/release")
    def release(task_id: str):
        record = register(task_id)
        if not record["waiting"]:
            raise HTTPException(409, "Reference continuation is not waiting")
        record["gate"].set()
        return {"released": True}

    metadata = {"offline_network": True, "resume": resume, "worker_pid": os.getpid()}
    if contention_diagnostics:
        # Reached only after the synthetic fixture ownership marker was validated.
        # Production startup never imports this optional observer.
        spec = importlib.util.spec_from_file_location("reference_contention", root / "scripts/progressive-slo-contention.py")
        diagnostics = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(diagnostics)
        collector = diagnostics.install(main.app, stack)

        @main.app.get("/_fixture/contention")
        def contention_snapshot():
            return collector.snapshot()

        diagnostic_route = main.app.routes[-1]
        stack.callback(lambda: main.app.routes.remove(diagnostic_route))
        if contention_output is not None:
            output = contention_output.resolve(strict=True)
            filenames = {"before-restart": "contention-before-restart.json", "final": "contention-final.json"}

            @main.app.post("/_fixture/contention/{stage}", status_code=204)
            def save_contention_snapshot(stage: str):
                filename = filenames.get(stage)
                if filename is None:
                    raise HTTPException(404, "Unknown contention stage")
                snapshot = collector.snapshot()
                assert snapshot["schema_version"] == 1
                encoded = json.dumps(snapshot, indent=2, allow_nan=False).encode("utf-8")
                if len(encoded) > 8 * 1024 * 1024:
                    raise HTTPException(500, "Contention snapshot exceeded its byte limit")
                try:
                    with (output / filename).open("xb") as file:
                        file.write(encoded)
                except FileExistsError:
                    raise HTTPException(409, "Contention snapshot already exists") from None

            save_route = main.app.routes[-1]
            stack.callback(lambda: main.app.routes.remove(save_route))
        metadata["contention_diagnostics"] = True
    return main.app, metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--contention-diagnostics", action="store_true")
    parser.add_argument("--contention-output", type=Path)
    args = parser.parse_args()
    with ExitStack() as stack:
        app, fixture = configure_fixture(Path(__file__).resolve().parents[1], args.data_dir.absolute(), stack, resume=args.resume,
            contention_diagnostics=args.contention_diagnostics, contention_output=args.contention_output)
        import uvicorn
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(128)
            origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
            os.environ["LEARNNOTE_BACKEND_ORIGIN"] = origin
            print(json.dumps({"fixture_origin": origin, **fixture}), flush=True)
            uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[listener])


if __name__ == "__main__":
    main()
