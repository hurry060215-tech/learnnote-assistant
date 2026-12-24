"""Pre-extraction ZIP bytes and public contracts, using synthetic artifacts only."""
from __future__ import annotations

from contextlib import ExitStack, chdir
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from app import main
from app.models import FrameGrid, TaskRecord


FIXTURE = Path(__file__).parent / "fixtures" / "task_archives_v1.json"
CLAIM_V7_EXPORT = Path(__file__).parent / "fixtures" / "task_archives_claim_v7_projection.json"
EXPORTS = ("bundle", "sanitized-bundle", "support-package")
CASES = (("bundle", True, False), ("bundle", True, True), ("bundle", False, False),
         ("sanitized-bundle", True, False), ("sanitized-bundle", False, False),
         ("support-package", True, False))
NOTE = "# Synthetic café 中文 🧭\r\n\r\n**【待核对：未找到支持来源】** 保留原文。\r\n"
ANNOTATION = {"id": "synthetic-annotation", "text": "\r\n  const cafe\u0301 = '🧭';\r\n\treturn x;\r\n",
              "quote": "原文", "anchor": {"source_id": "archive-fixture", "target_id": "claim-fixture"}}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def member_bytes(member):
    return member["text"].encode("utf-8") if "text" in member else bytes.fromhex(member["hex"])


def member_content(content):
    try:
        return {"text": content.decode("utf-8")}
    except UnicodeDecodeError:
        return {"hex": content.hex()}


UPLOAD_MODELS = (
    "Body_api_knowledge_import_file_api_knowledge_import_file_post",
    "Body_api_library_material_import_api_library_materials_import_post",
    "Body_api_library_material_preview_api_library_materials_preview_post",
    "Body_api_library_restore_api_library_restore_post",
    "Body_api_preflight_local_api_media_preflight_local_post",
    "Body_apply_api_library_catalog_recovery_apply_post",
    "Body_create_from_local_api_tasks_from_local_post",
    "Body_preview_api_library_catalog_recovery_preview_post",
)


def project_upload_formats(schema):
    # FastAPI 0.168 adds the OpenAPI binary format to these eight existing
    # octet-stream fields. Validate the entire set, then compare the remaining
    # schema and all route identities with the original, unchanged fixture.
    files = []
    for model in UPLOAD_MODELS:
        prop = schema["components"]["schemas"][model]["properties"]["file"]
        files.append(prop["anyOf"][0] if model.startswith("Body_create_from_local_") else prop)
    if not any("format" in prop for prop in files):
        return
    if not all(prop.get("type") == "string" and prop.get("contentMediaType") == "application/octet-stream"
               and prop.get("format") == "binary" for prop in files):
        raise AssertionError("Unexpected multipart upload schema")
    for prop in files:
        del prop["format"]


def public_contract():
    schema = copy.deepcopy(main.app.openapi())
    project_upload_formats(schema)
    # Release metadata changes independently of API structure. Keep the original
    # snapshot's version while freezing every route, schema and other info field.
    schema["info"]["version"] = "0.2.17"
    # The new default accent is additive. Keep the old enum order and every
    # other appearance field in the frozen baseline comparison.
    accents = schema["components"]["schemas"]["ReadingPatch"]["properties"]["accent"]["anyOf"][0]["enum"]
    accents.remove("clay")
    # The library read model adds only one summary route and opt-in document
    # paging. Freeze the original full task/detail/export and default list API.
    schema["paths"].pop("/api/tasks/catalog")
    # The read-only source search has a separate request/response regression.
    # All older library operations and exported representations stay frozen.
    schema["paths"].pop("/api/library/passages/search")
    schema["components"]["schemas"].pop("PassageSearch")
    # Explicit, per-client pairing replaces the old automatic token issue.
    # Retain the previous route shape and test the new responses separately.
    for action in ("challenge", "confirm", "clients", "revoke", "cancel"):
        schema["paths"].pop(f"/api/pairing/{action}")
    retired = schema["paths"]["/api/pairing/issue"]["get"]
    if retired["description"] != "Retired. Use the workspace to start a user-approved pairing.":
        raise AssertionError("Unexpected pairing contract")
    retired["description"] = "Issue a short-lived token to a local extension during pairing."
    # The explicitly confirmed per-task workspace cleanup has separate tests.
    schema["paths"].pop("/api/tasks/{task_id}/storage/preview")
    schema["paths"].pop("/api/tasks/{task_id}/storage/reclaim")
    schema["components"]["schemas"].pop("ReclaimTaskStorage")
    material_list = schema["paths"]["/api/library/materials"]["get"]
    material_list["parameters"] = [p for p in material_list["parameters"]
                                   if p["name"] not in {"standalone", "q", "cursor"}]
    # #158 adds one independently tested read-only bounded paging endpoint.
    # Preserve every legacy operation and all stored/exported schema bytes.
    schema["paths"].pop("/api/tasks/{task_id}/community-context/page")
    # #151 adds exactly this independently tested endpoint/model. Preserve the
    # frozen pre-extraction contract for every pre-existing operation/schema;
    # arbitrary new or changed routes must still fail this comparison.
    schema["paths"].pop("/api/tasks/editions/{kind}/{source_id}/personal-review")
    schema["components"]["schemas"].pop("PersonalReviewRequest")
    # The opt-in chapter review adds three independently tested operations. They
    # do not mutate notes, but confirm sends one potentially billable model call.
    # Freeze every existing operation, task schema and export byte.
    for suffix in ("", "/preview", "/confirm"):
        schema["paths"].pop("/api/tasks/{task_id}/section-review" + suffix)
    for name in ("SectionReviewPreview", "SectionReviewConfirm"):
        schema["components"]["schemas"].pop(name)
    # #142 adds two independently tested read-only relation endpoints. Keep
    # the frozen contract for all pre-existing routes and archive/schema bytes.
    for path in ("/api/concept-relations", "/api/concept-relations/preview"):
        schema["paths"].pop(path)
    # Explicit task-only catalog rescue adds two separately tested operations;
    # every pre-existing route and task/archive schema remains frozen.
    for path in ("/api/library/catalog/tasks/preview", "/api/library/catalog/tasks/apply"):
        schema["paths"].pop(path)
    schema["components"]["schemas"].pop("TaskRecoveryApply")
    # #138 adds explicit course retry/review/admission only. Keep all existing
    # operations, TaskRecord schema and archive bytes frozen independently.
    for suffix in ("retry", "upgrade-preview", "upgrade-preview/{preview_id}", "upgrade"):
        schema["paths"].pop("/api/courses/{course_id}/episodes/{episode_id}/" + suffix)
    for name in ("EpisodeRetry", "EpisodeUpgradePreview", "EpisodeUpgrade"):
        schema["components"]["schemas"].pop(name)
    # #158 adds only local reviewed community preview/save. Their strict request
    # schemas and operations are independently checked in test_community_capture.
    for suffix in ("preview", "save"):
        schema["paths"].pop("/api/tasks/{task_id}/community-context/" + suffix)
    for name in ("CommunityPreviewRequest", "CommunitySaveRequest", "VisibleCommunityItem"):
        schema["components"]["schemas"].pop(name)
    # Optional #158 opinion questions add one local preview and a nullable
    # consent field; strict schema/stream-only admission is tested separately.
    schema["paths"].pop("/api/tasks/{task_id}/qa/preview")
    for name in ("SelectedOpinionPreviewRequest", "SelectedOpinionConsent"):
        schema["components"]["schemas"].pop(name)
    schema["components"]["schemas"]["TaskQuestionRequest"]["properties"].pop("selected_opinions")
    # Optional same-task topic IDs scope followups; older requests and archives retain their shape.
    schema["components"]["schemas"]["TaskQuestionRequest"]["properties"].pop("conversation_id")
    # Choosing an already linked account adds one optional model-save flag.
    # Its type and opt-in default are checked separately below. Keep the
    # complete legacy request, operation and all other schemas frozen.
    schema["components"]["schemas"]["ModelConnectionSaveRequest"]["properties"].pop("use_connected_account")
    # #135/#146 add only per-request captured-page scopes and reviewed-start
    # parameters. Their strict defaults and stale-source enforcement have their
    # own contracts; every pre-existing field and /start operation stays frozen.
    for field in ("allow_model_page_context", "allow_page_text_fallback"):
        schema["components"]["schemas"]["CurrentPageTaskRequest"]["properties"].pop(field)
    operation = schema["paths"]["/api/tasks/{task_id}/start"]["post"]
    additions = {"allow_model_page_context", "allow_page_text_fallback", "review_fingerprint"}
    operation["parameters"] = [parameter for parameter in operation["parameters"]
        if not (parameter["in"] == "query" and parameter["name"] in additions)]
    # Diagnostic exports retain their Markdown default and add one independently
    # tested JSON format query. All prior routes and schemas remain frozen.
    operation = schema["paths"]["/api/tasks/{task_id}/exports/diagnostics"]["get"]
    operation["parameters"] = [p for p in operation["parameters"] if p["name"] != "format"]
    return {
        "paths": {f"/api/tasks/{{task_id}}/exports/{name}": schema["paths"][f"/api/tasks/{{task_id}}/exports/{name}"] for name in EXPORTS},
        "openapi_sha256": digest(schema),
        "task_schema_sha256": digest(TaskRecord.model_json_schema()),
        # FastAPI may retain included routers as lazy route containers. The
        # ordered public operations include their routes on every supported version.
        "routes_sha256": digest([(path, method, operation["operationId"])
                                  for path, methods in schema["paths"].items()
                                  for method, operation in methods.items()
                                  if isinstance(operation, dict) and "operationId" in operation]),
    }


def archive_case(kind, rich, annotations=False, *, claim_map=None):
    """Exercise the legacy handlers and real ZIP file copying with fixed inputs."""
    with tempfile.TemporaryDirectory() as tmp, chdir(tmp), ExitStack() as stack:
        assets = {"artifacts/captions.vtt": b"WEBVTT\r\n\r\n00:00.000 --> 00:03.000\r\nSynthetic\r\n",
                  "artifacts/grid.png": b"synthetic-grid\x00\xff", "artifacts/note.md": NOTE.encode(),
                  "artifacts/task.json.bak": b"untouched-backup", "artifacts/events.jsonl": b"untouched-events",
                  "artifacts/claim_evidence_map.json": json.dumps(claim_map, ensure_ascii=False).encode(),
                  "artifacts/personal_annotations.json": json.dumps(ANNOTATION, ensure_ascii=False).encode()}
        for name, content in assets.items():
            path = Path(name)
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
            os.utime(path, (1780000000, 1780000000))
        task = TaskRecord(id="archive-fixture", title="Synthetic 中文 café 🧭", source_type="local",
                          created_at="2026-10-09T00:00:00+00:00", updated_at="2026-10-09T00:00:00+00:00",
                          note_path="artifacts/note.md", subtitle_path="artifacts/captions.vtt" if rich else "",
                          frame_grids=[FrameGrid(path="artifacts/grid.png", url="/synthetic-grid", start=0, end=3, frame_count=1),
                                       FrameGrid(path="artifacts/missing.png", url="/missing", start=3, end=6, frame_count=1)] if rich else [],
                          summary_diagnostics={"page_text_char_count": 12} if rich else {})
        transcript = {"source": "synthetic", "segments": [{"start": 0, "end": 3, "text": "中文 café 🧭"}]}
        visual_index = {"windows": [{"id": "W001", "text": "合成画面"}]} if rich else {"windows": []}
        history = [{"id": "qa-fixture", "answer": "Synthetic answer", "citations": []}] if rich else []
        claims = {"schema_version": 6, "claims": [{"id": "claim-fixture", "text": "保留待核对文字", "status": "pending_review"}],
                  "counts": {"pending_review": 1}, "quality": {"review_required": True}} if rich else {}
        if claim_map is not None:
            claims = claim_map
        patches = {"get_task": task, "read_note": NOTE if rich else "", "read_transcript": transcript,
                   "read_visual_index": visual_index, "read_task_qa_history": history, "read_json": claims,
                   "read_resource_inventory": {"candidate_count": 2} if rich else {},
                   "read_page_preflight_report": {"ready": False, "code": "synthetic"} if rich else {},
                   "render_bundle_manifest": {"schema_version": 1, "task": {"id": task.id}},
                   "render_diagnostics_markdown": "Synthetic diagnostics\n", "render_task_audit_markdown": "Synthetic audit\n",
                   "render_visual_windows_markdown": "Synthetic windows\n", "render_qa_history_markdown": "Synthetic QA\n",
                   "read_task_events": [{"event": "synthetic", "message": "Authorization: Bearer SYNTHETIC_PRIVATE", "details": {"progress": 12}}]}
        for name, value in patches.items():
            stack.enter_context(patch.object(main, name, return_value=value))
        # This frozen serializer fixture intentionally uses legacy relative paths
        # and a missing image. Ownership/admission is tested with real selected
        # task roots in test_task_export_boundary, not by rewriting archive bytes.
        stack.enter_context(patch.object(main, "owned_bundle_writer", side_effect=lambda task, writer: writer))
        stack.enter_context(patch("app.personal_notes.list_annotations", return_value=[ANNOTATION]))
        # ZipFile stores local timestamps. Freeze both generated and file-backed
        # entries so local before/after whole-archive byte comparison is exact.
        stack.enter_context(patch("zipfile.time.localtime", return_value=(2026, 10, 9, 0, 0, 0, 4, 282, 0)))
        # Keep the reviewed diagnostic serializer bytes at their original runtime
        # version; test_diagnostic_report separately checks the live APP_VERSION.
        stack.enter_context(patch("app.diagnostic_report.APP_VERSION", "0.2.15"))
        exporter = {"bundle": main.api_export_bundle, "sanitized-bundle": main.api_export_sanitized_bundle,
                    "support-package": main.api_export_support_package}[kind]
        response = exporter(task.id, include_annotations=annotations) if kind == "bundle" else exporter(task.id)
        assert {name: Path(name).read_bytes() for name in assets} == assets
        with ZipFile(io.BytesIO(response.body)) as archive:
            snapshot = {"status": response.status_code, "headers": dict(response.headers),
                        "members": [{"name": info.filename, **member_content(archive.read(info)), "compression": info.compress_type}
                                    for info in archive.infolist()]}
        return snapshot, response.body


class TaskArchiveContracts(unittest.TestCase):
    def test_complete_openapi_operation_order_and_task_schema_unchanged(self):
        from app import APP_VERSION
        self.assertEqual(main.app.openapi()["info"]["version"], APP_VERSION)
        self.assertEqual(public_contract(), json.loads(FIXTURE.read_text(encoding="utf-8"))["api"])

    def test_only_the_complete_binary_upload_annotation_is_compatible(self):
        raw = copy.deepcopy(main.app.openapi())
        files = []
        for model in UPLOAD_MODELS:
            prop = raw["components"]["schemas"][model]["properties"]["file"]
            files.append(prop.get("anyOf", [prop])[0])
        for item in files:
            item.pop("format", None)
        original = copy.deepcopy(raw)
        project_upload_formats(raw)
        self.assertEqual(raw, original)
        for item in files:
            item["format"] = "binary"
        valid = copy.deepcopy(raw)
        project_upload_formats(valid)
        self.assertEqual(valid, original)
        for invalid in ({}, {"format": "uri"}, {"format": "binary", "contentMediaType": "text/plain"}):
            with self.subTest(invalid=invalid):
                altered = copy.deepcopy(raw)
                field = altered["components"]["schemas"][UPLOAD_MODELS[0]]["properties"]["file"]
                field.pop("format")
                field.update(invalid)
                with self.assertRaises(AssertionError):
                    project_upload_formats(altered)

    def test_model_account_choice_is_optional_and_off_for_legacy_requests(self):
        from app.routers.system import ModelConnectionSaveRequest

        schema = main.app.openapi()["components"]["schemas"]["ModelConnectionSaveRequest"]
        self.assertNotIn("use_connected_account", schema.get("required", []))
        self.assertEqual(schema["properties"]["use_connected_account"], {
            "title": "Use Connected Account", "type": "boolean", "default": False,
        })
        legacy = {"provider": "openrouter", "base_url": "https://openrouter.ai/api/v1",
                  "model": "openrouter/auto", "use_saved_connection": True}
        request = ModelConnectionSaveRequest.model_validate(legacy)
        self.assertIs(request.use_connected_account, False)
        self.assertEqual(request.model_dump(exclude_unset=True), legacy)
        explicit = ModelConnectionSaveRequest.model_validate({**legacy, "use_connected_account": True})
        self.assertIs(explicit.use_connected_account, True)

    def test_actual_member_bytes_order_headers_and_unchanged_source_backups(self):
        expected = json.loads(FIXTURE.read_text(encoding="utf-8"))["archives"]
        migration = json.loads(CLAIM_V7_EXPORT.read_text(encoding="utf-8"))["archives"]
        for case in CASES:
            with self.subTest(case=case):
                snapshot, _ = archive_case(*case)
                frozen = copy.deepcopy(expected[str(case)])
                if str(case) in migration:
                    # Only the exported legacy claim projection and resulting
                    # ZIP length intentionally change. Every other member and
                    # header retains the original frozen byte-level contract.
                    change = migration[str(case)]
                    frozen["headers"]["content-length"] = change["content_length"]
                    member = next(item for item in frozen["members"] if item["name"] == "claim_evidence_map.json")
                    member["text"] = change["claim_map_text"]
                if case[0] == "support-package":
                    # Intentional privacy migration only: same four members,
                    # strict contents and generic filename, frozen separately.
                    frozen = json.loads((FIXTURE.parent / "task_archives_diagnostic_report_v1.json").read_text(encoding="utf-8"))
                self.assertEqual(snapshot, frozen)

    def test_old_direct_export_is_downgraded_without_mutating_raw_maps_or_personal_bytes(self):
        raw = {"schema_version": 6, "claims": [{"claim_id": "legacy-direct", "text": "It is safe.",
            "claim_type": "transcript", "verification": "direct", "review_required": False,
            "evidence_ids": ["old-source"], "candidate_evidence_ids": ["other-candidate"]}],
            "counts": {"transcript": 1}, "quality": {"direct_count": 1, "supported_count": 1, "coverage_ratio": 1}}
        before = copy.deepcopy(raw)
        for kind in ("bundle", "sanitized-bundle"):
            snapshot, _ = archive_case(kind, True, True, claim_map=raw)
            exported = json.loads(next(item["text"] for item in snapshot["members"] if item["name"] == "claim_evidence_map.json"))
            self.assertEqual(raw, before)
            self.assertEqual(exported["claims"][0]["verification"], "pending_review")
            self.assertEqual(exported["claims"][0]["evidence_ids"], [])
            self.assertEqual(exported["claims"][0]["candidate_evidence_ids"], ["other-candidate", "old-source"])
            self.assertEqual(exported["quality"]["direct_count"], 0)
            self.assertEqual(exported["quality"]["supported_count"], 0)
            self.assertEqual(exported["counts"]["transcript"], 0)

    def test_missing_task_errors_and_query_validation_keep_http_contract(self):
        client = TestClient(main.app)
        with patch.object(main, "get_task", side_effect=FileNotFoundError):
            for export in EXPORTS:
                response = client.get(f"/api/tasks/missing/exports/{export}")
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json(), {"detail": "Task not found"})
            self.assertEqual(client.get("/api/tasks/missing/exports/bundle?include_annotations=invalid").status_code, 422)

    def test_no_artifacts_and_annotation_default_remain_explicit(self):
        task = TaskRecord(id="empty", title="Synthetic", source_type="local", created_at="fixed", updated_at="fixed")
        with ExitStack() as stack:
            for name, value in {"get_task": task, "read_note": "", "read_transcript": {}, "read_visual_index": {},
                                "read_task_qa_history": [], "read_json": {}, "read_resource_inventory": {},
                                "read_page_preflight_report": {}}.items():
                stack.enter_context(patch.object(main, name, return_value=value))
            client = TestClient(main.app)
            for kind, detail in (("bundle", "Task artifacts not found"), ("sanitized-bundle", "Shareable study artifacts not found")):
                response = client.get(f"/api/tasks/empty/exports/{kind}")
                self.assertEqual((response.status_code, response.json()), (404, {"detail": detail}))
        plain, _ = archive_case("bundle", True)
        personal, _ = archive_case("bundle", True, True)
        self.assertNotIn("personal_annotations.json", [item["name"] for item in plain["members"]])
        member = next(item for item in personal["members"] if item["name"] == "personal_annotations.json")
        self.assertEqual(json.loads(member_bytes(member)), {"schema_version": 2, "task_id": "archive-fixture", "annotations": [ANNOTATION]})

    def test_support_privacy_and_sanitized_member_allowlist(self):
        support, _ = archive_case("support-package", True)
        self.assertEqual([item["name"] for item in support["members"]], ["manifest.json", "events.json", "diagnostics.md", "audit.md"])
        self.assertNotIn(b"SYNTHETIC_PRIVATE", b"".join(member_bytes(item) for item in support["members"]))
        safe, _ = archive_case("sanitized-bundle", True)
        self.assertEqual([item["name"] for item in safe["members"]], ["manifest.json", "note.md", "transcript.json", "visual_index.json", "qa_history.json", "claim_evidence_map.json"])
        self.assertEqual(member_bytes(next(item for item in safe["members"] if item["name"] == "note.md")), NOTE.encode())

    def test_main_file_writer_alias_and_history_filename_stay_patchable(self):
        with patch.object(main, "_write_file_if_exists") as writer, patch.object(main, "QA_HISTORY_FILE", "legacy-qa.json"):
            archive, _ = archive_case("bundle", True)
        self.assertEqual([call.args[1:] for call in writer.call_args_list], [
            ("artifacts/captions.vtt", "subtitles/captions.vtt"),
            ("artifacts/grid.png", "grids/grid.png"), ("artifacts/missing.png", "grids/missing.png")])
        self.assertIn("legacy-qa.json", [item["name"] for item in archive["members"]])

    def test_serializer_imports_without_api_processor_or_storage(self):
        subprocess.run([sys.executable, "-c", "import sys; import app.task_archives; "
                        "assert not {'app.main', 'app.processor', 'app.downloader', 'app.storage', 'app.personal_notes'} & sys.modules.keys()"],
                       check=True, capture_output=True, text=True)

    def test_serializer_uses_only_supplied_data_and_does_not_mutate_it(self):
        from app.task_archives import StudyArchive, build_sanitized_archive
        task = TaskRecord(id="pure", title="Synthetic", source_type="local", created_at="fixed", updated_at="fixed")
        transcript = {"segments": [{"text": "Unmodified café 中文 🧭", "start": 0, "end": 1}]}
        data = StudyArchive(task=task, note=NOTE, transcript=transcript, visual_index={}, qa_history=[], claim_map={})
        original = task.model_dump(mode="json"), json.dumps(transcript)
        with patch("app.storage.get_task", side_effect=AssertionError("Unexpected storage read")):
            content = build_sanitized_archive(data)
        with ZipFile(io.BytesIO(content)) as archive:
            self.assertEqual(archive.read("note.md"), NOTE.encode())
            self.assertEqual(json.loads(archive.read("transcript.json")), transcript)
        self.assertEqual((task.model_dump(mode="json"), json.dumps(transcript)), original)


if __name__ == "__main__":
    unittest.main()
