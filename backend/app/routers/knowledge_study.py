from __future__ import annotations

from .pdf_upload import admit_pdf_upload, run_upload_work

from pathlib import Path
from urllib.parse import quote
from uuid import uuid4
from datetime import datetime, timezone

from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from fastapi.responses import Response

from .community_capture import community_capture_router
from ..community import add_community_context, clear_all_community_context, clear_community_context, community_settings, delete_community_item, list_community_context, sample_community_context, set_community_enabled
from ..community_paging import community_page_source, list_community_page
from ..document_exports import DocumentExportUnavailable, build_docx_export, build_html_export, build_pdf_export, build_structured_export, normalize_export_options
from ..embeddings import embedding_status
from ..knowledge import add_evidence, answer_from_evidence, evidence_by_ids, evidence_for_task, extract_import_text_with_metadata, preserve_raw_import, redecode_evidence, remove_evidence, search_evidence
from ..personal_storage import RECOVERY_MESSAGE, PersonalRecoveryRequired
from ..learning_backup import export_learning_backup, restore_learning_backup
from ..models import SourceEvidence, StudyCard, StudyCardPositionRequest, StudyCardStatusRequest, StudyPlanUpdateRequest, StudyReviewRequest
from ..study import activity_summary, clear_study_data, due_cards, export_study_data, get_study_plan, list_cards, propose_cards, record_activity, review_card, review_history, save_cards, set_card_position, set_card_status, study_dashboard, study_summary, update_study_plan
from ..storage import get_task, read_json
from ..study import initialize_study_timezone, quiz_evidence_eligible, edit_card_content, delete_study_card
from ..study import rebuild_study_schedules
from ..study import question_for_card, submit_answer
from ..courses import course_evidence_ids
from ..task_artifacts import read_task_note, read_task_transcript
from ..learning_spaces import list_space_practice
from ..config import DATA_DIR
from ..storage import atomic_write_text
import json
import re
from pydantic import BaseModel, ConfigDict, Field


knowledge_router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])
study_router = APIRouter(prefix="/api/study", tags=["study"])
task_study_router = APIRouter(prefix="/api/tasks", tags=["study"])


class UnifiedExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: str = Field(default="html", pattern=r"^(html|docx|pdf|markdown)$")
    options: dict = Field(default_factory=dict)
    annotations: str = Field(default="", max_length=100000)
    practice: list[dict] = Field(default_factory=list, max_length=200)
    space_id: str = Field(default="", max_length=64)


def _export_presets_path():
    return DATA_DIR / "export-presets.json"


def _read_export_preset_records() -> list[dict]:
    path = _export_presets_path()
    if not path.is_file():
        return []
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return []
    if not isinstance(value, dict):
        return []
    # Both historical storage formats remain readable. One canonical writer
    # prevents POST and named PUT from erasing each other's presets.
    if isinstance(value.get("presets"), list):
        records = value["presets"]
    else:
        records = [{"name": name, "options": options} for name, options in value.items() if isinstance(options, dict)]
    import hashlib
    normalized = {}
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("options"), dict):
            continue
        name = str(record.get("name") or "").strip()[:120]
        if name:
            normalized[name] = {
                "id": str(record.get("id") or hashlib.sha256(name.encode("utf-8")).hexdigest()[:32])[:128],
                "name": name,
                "options": normalize_export_options(record["options"]),
                "updated_at": str(record.get("updated_at") or "")[:64],
            }
    return list(normalized.values())


def _write_export_preset_records(records: list[dict]) -> None:
    atomic_write_text(_export_presets_path(), json.dumps({"schema_version": 1, "presets": records}, ensure_ascii=False, indent=2))


@study_router.get("/export-fonts")
def api_export_fonts() -> dict:
    from ..document_exports import available_export_fonts
    return {"fonts": available_export_fonts()}


@study_router.get("/export-presets")
def api_export_presets() -> dict:
    # Built-ins never enter the personal preset store. A personal preset may
    # retain any historical name, including "print", without colliding with one.
    built_in_presets = [
        {"id": template, "name": name, "read_only": True,
         "options": normalize_export_options({"template": template})}
        for template, name in (("print", "打印 / Print"),
                               ("academic", "学术 / Academic"),
                               ("compact", "紧凑 / Compact"))
    ]
    return {"presets": _read_export_preset_records(), "built_in_presets": built_in_presets}


@study_router.put("/export-presets/{name}")
def api_save_export_preset(name: str, payload: dict | None = Body(default=None)) -> dict:
    safe_name = str(name or "").strip()[:80]
    if not safe_name or not re.fullmatch(r"[\w\-\u4e00-\u9fff ]+", safe_name):
        raise HTTPException(status_code=422, detail={"code": "export_preset_name_invalid", "message": "预设名称只能包含中文、字母、数字、空格、下划线或短横线。"})
    records = _read_export_preset_records()
    options = normalize_export_options((payload or {}).get("options") if isinstance((payload or {}).get("options"), dict) else payload or {})
    previous = next((item for item in records if item["name"] == safe_name), None)
    item = {"id": previous["id"] if previous else uuid4().hex, "name": safe_name, "options": options, "updated_at": datetime.now(timezone.utc).isoformat()}
    _write_export_preset_records([existing for existing in records if existing["name"] != safe_name] + [item])
    return {"name": safe_name, "options": options}


@study_router.delete("/export-presets/{name}")
def api_delete_export_preset(name: str) -> dict:
    records = _read_export_preset_records()
    safe_name = str(name or "")
    if not any(item["name"] == safe_name for item in records):
        raise HTTPException(status_code=404, detail={"code": "export_preset_not_found", "message": "导出预设不存在。"})
    _write_export_preset_records([item for item in records if item["name"] != safe_name])
    return {"name": safe_name, "deleted": True}


@study_router.get("/cards/{card_id}/schedule-preview")
def api_schedule_preview(card_id: str):
    from ..study import review_schedule_preview
    try:
        return review_schedule_preview(card_id)
    except ValueError as exc:
        raise HTTPException(404, "卡片不存在。") from exc


@knowledge_router.post("/evidence")
def api_knowledge_evidence(evidence: SourceEvidence) -> dict:
    try:
        stored = add_evidence(evidence)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc), "message": "证据文本不能为空。"}) from exc
    return {"ok": True, "evidence": stored.model_dump(mode="json")}


@knowledge_router.post("/import-file")
async def api_knowledge_import_file(file: UploadFile = File(...), encoding: str = "") -> dict:
    with admit_pdf_upload(file.filename or "", file.content_type or "") as admission:
        filename = Path(file.filename or "evidence.txt").name
        content = bytearray()
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            content.extend(chunk)
            if len(content) > 20 * 1024 * 1024:
                raise HTTPException(status_code=413, detail={"code": "evidence_file_too_large", "message": "导入文件不能超过 20 MB。"})
        try:
            text, source_type, decoding = await run_upload_work(admission, extract_import_text_with_metadata, filename, bytes(content), file.content_type or "", encoding=encoding)
            raw_info = preserve_raw_import(bytes(content), filename)
            import hashlib
            decoding.update({
                "raw_sha256": raw_info["sha256"],
                "raw_byte_count": raw_info["byte_count"],
                "source_revision": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "filename": filename,
                "content_type": file.content_type or "",
                "decoding_hint": encoding.strip()[:40],
            })
            stored = add_evidence(SourceEvidence(
                source_type=source_type,
                title=Path(filename).stem[:500],
                source_uri=f"local://{filename}",
                locator="file",
                text=text,
                metadata=decoding,
            ))
        except ValueError as exc:
            code = str(exc)
            message = {
                "text_encoding_unsupported": "无法可靠识别资料编码；请通过 encoding 参数选择文字编码后重试。",
                "text_mojibake_detected": "检测到高置信度乱码；请检查或重新选择文字编码后重试。",
                "extracted_text_too_large": "资料解压后的文本超过 500 万字，请拆分后再导入。",
                "pdf_page_limit_exceeded": "PDF 页数超过 500 页，请拆分后再导入。",
            }.get(code, "无法从该文件提取可检索文本。")
            raise HTTPException(status_code=422, detail={"code": code, "message": message}) from exc
        return {"ok": True, "evidence": stored.model_dump(mode="json")}


@knowledge_router.get("/evidence/{evidence_id}")
def api_evidence_source(evidence_id: str) -> dict:
    items = evidence_by_ids([evidence_id], limit=1)
    if not items:
        raise HTTPException(status_code=404, detail={"code": "evidence_missing", "message": "出处已删除或不可用，请重新关联原文。"})
    return {"evidence": items[0]}


@knowledge_router.post("/evidence/{evidence_id}/redecode")
def api_redecode_evidence(evidence_id: str, payload: dict | None = Body(default=None)) -> dict:
    """Re-decode preserved local bytes without fetching or replacing raw input."""

    encoding = str((payload or {}).get("encoding") or "").strip()[:40]
    try:
        return {"ok": True, "evidence": redecode_evidence(evidence_id, encoding)}
    except ValueError as exc:
        code = str(exc)
        messages = {
            "evidence_not_found": "证据不存在。",
            "raw_import_missing": "没有找到该证据保存的原始字节，无法安全重解码。",
            "pdf_redecode_not_supported": "PDF 不是字符编码问题，请使用扫描 PDF OCR 或重新导入。",
            "text_encoding_unsupported": "指定编码无法无损解码这份原文。",
            "text_mojibake_detected": "指定编码会产生高置信度乱码，已拒绝覆盖当前文本。",
        }
        raise HTTPException(status_code=422 if code != "evidence_not_found" else 404, detail={"code": code, "message": messages.get(code, "原文无法重解码。")}) from exc


@knowledge_router.get("/search")
def api_knowledge_search(q: str = "", limit: int = 12, mode: str = "lexical") -> dict:
    try:
        results = search_evidence(q, limit, mode)
    except RuntimeError as exc:
        if str(exc) == "local_embedding_unavailable":
            raise HTTPException(status_code=409, detail={"code": str(exc), "message": "可选本地 embedding 尚未安装。"}) from exc
        raise
    return {"query": q, "mode": mode, "results": results}


@knowledge_router.get("/embedding-status")
def api_knowledge_embedding_status() -> dict:
    return embedding_status()


@knowledge_router.delete("/evidence/{evidence_id}")
def api_knowledge_delete_evidence(evidence_id: str) -> dict:
    if not remove_evidence(evidence_id):
        raise HTTPException(status_code=404, detail={"code": "evidence_not_found", "message": "证据不存在。"})
    return {"ok": True, "evidence_id": evidence_id}


@knowledge_router.post("/ask")
def api_knowledge_ask(payload: dict | None = Body(default=None)) -> dict:
    body = payload or {}
    question = str(body.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=422, detail={"code": "question_required", "message": "请输入问题。"})
    try:
        return answer_from_evidence(question, int(body.get("limit") or 6), str(body.get("mode") or "lexical"))
    except RuntimeError as exc:
        if str(exc) == "local_embedding_unavailable":
            raise HTTPException(status_code=409, detail={"code": str(exc), "message": "可选本地 embedding 尚未安装。"}) from exc
        raise


@study_router.post("/proposals")
def api_study_proposals(payload: dict | None = Body(default=None)) -> dict:
    body = payload or {}
    raw_ids = body.get("evidence_ids") if isinstance(body.get("evidence_ids"), list) else []
    requested_ids = [str(value)[:128] for value in raw_ids[:100] if str(value).strip()]
    evidence = [SourceEvidence.model_validate(item) for item in evidence_by_ids(requested_ids, limit=100)]
    if not evidence:
        raise HTTPException(status_code=422, detail={"code": "canonical_evidence_required", "message": "请先选择资料库中的可追溯证据。"})
    return {"proposals": [card.model_dump(mode="json") for card in propose_cards(evidence, int(body.get("limit") or 20))]}


@task_study_router.post("/{task_id}/study-proposals")
def api_task_study_proposals(task_id: str, limit: int = 20) -> dict:
    try:
        task = get_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Task not found") from exc
    evidence = [SourceEvidence.model_validate(item) for item in evidence_for_task(task.id)]
    return {"task_id": task.id, "proposals": [card.model_dump(mode="json") for card in propose_cards(evidence, limit)]}


@study_router.post("/cards")
def api_study_cards(payload: dict | None = Body(default=None)) -> dict:
    body = payload or {}
    raw = body.get("cards") if isinstance(body.get("cards"), list) else []
    cards: list[StudyCard] = []
    if len(raw) > 100:
        raise HTTPException(status_code=413, detail={"code": "too_many_cards", "message": "单次最多保存 100 张卡片。"})
    for item in raw:
        if not isinstance(item, dict):
            continue
        front = str(item.get("front") or "").strip()[:1000]
        back = str(item.get("back") or "").strip()[:4000]
        evidence_ids = [str(value)[:128] for value in (item.get("source_evidence_ids") or [])[:8] if str(value).strip()]
        canonical = evidence_by_ids(evidence_ids, limit=8)
        canonical_ids = [str(value["evidence_id"]) for value in canonical if quiz_evidence_eligible(value)]
        if not front or not back or not evidence_ids or set(canonical_ids) != set(evidence_ids):
            continue
        cards.append(StudyCard(front=front, back=back, source_evidence_ids=canonical_ids))
    if not cards:
        raise HTTPException(status_code=422, detail={"code": "cards_required", "message": "至少确认一张记忆卡片。"})
    return {"cards": [card.model_dump(mode="json") for card in save_cards(cards)]}


def _study_scope_evidence_ids(course_id: str = "", task_id: str = "") -> set[str] | None:
    ids = course_evidence_ids(course_id) if course_id else None
    if task_id:
        get_task(task_id)
        from ..knowledge import evidence_ids_for_task
        task_ids = evidence_ids_for_task(task_id)
        ids = task_ids if ids is None else ids.intersection(task_ids)
    return ids


@study_router.get("/due")
def api_study_due(limit: int = 50, course_id: str = "", task_id: str = "") -> dict:
    try:
        ids = _study_scope_evidence_ids(course_id, task_id)
        return {"cards": [card.model_dump(mode="json") for card in due_cards(limit, ids)], "course_id": course_id, "task_id": task_id}
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=404, detail="课程不可用，请重新选择。") from exc


@study_router.get("/cards")
def api_study_list_cards(status: str = "", limit: int = 200) -> dict:
    return {"cards": [card.model_dump(mode="json") for card in list_cards(status, limit)]}


@study_router.patch("/cards/{card_id}")
def api_study_card_status(card_id: str, request: StudyCardStatusRequest) -> dict:
    try:
        card = set_card_status(card_id, request.status)
    except ValueError as exc:
        code = str(exc)
        status = 404 if code == "card_not_found" else 422
        raise HTTPException(status_code=status, detail={"code": code, "message": "卡片不存在或状态无效。"}) from exc
    return {"card": card.model_dump(mode="json")}


class StudyCardContentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    front: str = Field(min_length=1, max_length=1000)
    back: str = Field(min_length=1, max_length=4000)


@study_router.put("/cards/{card_id}/content")
def api_edit_study_card(card_id: str, request: StudyCardContentRequest) -> dict:
    try:
        return {"card": edit_card_content(card_id, request.front, request.back).model_dump(mode="json")}
    except ValueError as exc:
        raise HTTPException(status_code=404 if str(exc) == "card_not_found" else 422, detail=str(exc)) from exc


@study_router.delete("/cards/{card_id}")
def api_delete_study_card(card_id: str, confirm: str = "") -> dict:
    if confirm != "delete_card":
        raise HTTPException(status_code=400, detail="请确认永久删除卡片及其复习记录。")
    try:
        return delete_study_card(card_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@study_router.post("/cards/{card_id}/reorder")
def api_study_card_reorder(card_id: str, request: StudyCardPositionRequest) -> dict:
    try:
        card = set_card_position(card_id, request.position)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc), "message": "卡片不存在。"}) from exc
    return {"card": card.model_dump(mode="json")}


@study_router.get("/summary")
def api_study_summary() -> dict:
    return study_summary()


@study_router.get("/activity")
def api_study_activity(days: int = 30) -> dict:
    return activity_summary(days)


@study_router.post("/activity")
def api_record_study_activity(payload: dict | None = Body(default=None)) -> dict:
    body = payload or {}
    try:
        return {"ok": True, "activity": record_activity(str(body.get("kind") or ""), str(body.get("source_id") or ""), idempotency_key=str(body.get("idempotency_key") or ""))}
    except ValueError as exc:
        raise HTTPException(
            status_code=409 if str(exc) == "study_plan_paused" else 422,
            detail={"code": str(exc), "message": "学习计划已暂停，未记录本次学习动作。" if str(exc) == "study_plan_paused" else "活动类型必须是 reading、answer、self_assessment 或 review。"},
        ) from exc


@study_router.get("/dashboard")
def api_study_dashboard(limit: int = 12, activity_days: int = 14, course_id: str = "", task_id: str = "") -> dict:
    try:
        ids = _study_scope_evidence_ids(course_id, task_id)
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=404, detail="课程不可用，请重新选择。") from exc
    result = study_dashboard(limit, activity_days, ids)
    result["course_id"] = course_id
    result["task_id"] = task_id
    result["activity_scope"] = "all_sources"
    return result


@study_router.get("/reviews")
def api_study_reviews(card_id: str = "", limit: int = 200) -> dict:
    return {"reviews": review_history(card_id, limit)}


@study_router.post("/rebuild-schedule")
def api_rebuild_study_schedule(confirm: str = ""):
    if confirm != "rebuild_from_history":
        raise HTTPException(status_code=400, detail="请确认按评分历史重建调度。")
    return rebuild_study_schedules()


@study_router.get("/export")
def api_study_export() -> dict:
    return export_study_data()


@study_router.get("/backup")
def api_learning_backup() -> dict:
    try:
        backup = export_learning_backup()
        serialized_size = len(json.dumps(backup, ensure_ascii=False).encode("utf-8"))
    except PersonalRecoveryRequired as exc:
        raise HTTPException(409, {"code": "personal_restore_recovery_required", "message": RECOVERY_MESSAGE}) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(409, detail={
            "code": "learning_backup_incomplete",
            "message": "个人批注或笔记修改文件损坏、版本不兼容或不可读取，未导出不完整的备份。请先保留本地数据文件夹，检查修复后再导出。",
        }) from exc
    if serialized_size > 100_000_000:
        raise HTTPException(status_code=413, detail={"code": "learning_backup_too_large", "message": "学习备份超过 100 MB，无法导出为单个文件。"})
    return backup


@study_router.post("/backup/restore")
def api_restore_learning_backup(payload: dict | None = Body(default=None)) -> dict:
    value = payload or {}
    if len(json.dumps(value, ensure_ascii=False).encode("utf-8")) > 100_000_000:
        raise HTTPException(status_code=413, detail={"code": "learning_backup_too_large", "message": "学习备份超过 100 MB，未写入任何数据。"})
    try:
        return {"ok": True, "merge": restore_learning_backup(value)}
    except PersonalRecoveryRequired as exc:
        raise HTTPException(status_code=409, detail={
            "code": "personal_restore_recovery_required",
            "message": RECOVERY_MESSAGE,
        }) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail={
            "code": "learning_restore_write_failed",
            "message": "恢复写入失败，本次文件和学习记录已回退，请检查本地存储空间后重试。",
        }) from exc
    except ValueError as exc:
        code = str(exc)
        raise HTTPException(
            status_code=422,
            detail={"code": code, "message": "学习备份无效或版本不兼容，现有学习资料未覆盖。"},
        ) from exc


@study_router.delete("/data")
def api_clear_study_data(confirm: str = "") -> dict:
    if confirm != "delete_all_study_data":
        raise HTTPException(status_code=400, detail={"code": "confirmation_required", "message": "永久删除全部学习记录前需要明确确认。"})
    return {"ok": True, **clear_study_data()}


@study_router.get("/plan")
def api_study_plan() -> dict:
    return {"plan": get_study_plan().model_dump(mode="json")}


@study_router.put("/plan")
def api_update_study_plan(request: StudyPlanUpdateRequest) -> dict:
    try:
        return {"plan": update_study_plan(request.title, request.daily_target, request.paused, request.timezone).model_dump(mode="json")}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc), "message": "请选择有效的 IANA 时区，例如 Asia/Shanghai。"}) from exc


@study_router.post("/plan/initialize")
def api_initialize_study_plan(request: StudyPlanUpdateRequest) -> dict:
    try:
        return {"plan": initialize_study_timezone(request.timezone or "UTC").model_dump(mode="json")}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc), "message": "无法识别本地时区，请在学习计划中选择时区。"}) from exc


class QuizAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    answer: str = Field(min_length=1, max_length=128)
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9._:-]{1,128}$")


def _quiz_public_error(exc: ValueError) -> HTTPException:
    # Select literal public values; exception details can contain local paths
    # or source text and must never become a response body.
    errors = {
        "card_not_found": (404, "card_not_found", "卡片不存在，请重新打开复习。"),
        "card_not_active": (409, "card_not_active", "卡片已暂停，请恢复后再作答。"),
        "study_plan_paused": (409, "study_plan_paused", "学习计划已暂停，请恢复后再作答。"),
        "quiz_question_changed": (409, "quiz_question_changed", "题目或依据已改变，请重新打开复习。"),
        "quiz_submission_conflict": (409, "quiz_submission_conflict", "本次提交已使用其他答案，请重新打开复习。"),
        "invalid_quiz_answer": (422, "invalid_quiz_answer", "请填写有效的原文术语。"),
        "quiz_idempotency_key_required": (422, "quiz_idempotency_key_required", "提交标识无效，请重新打开复习。"),
    }
    status, code, message = errors.get(str(exc), (422, "quiz_unavailable", "填空题暂不可用，请重新打开复习。"))
    return HTTPException(status_code=status, detail={"code": code, "message": message})


@study_router.get("/cards/{card_id}/quiz")
def api_study_quiz(card_id: str) -> dict:
    try:
        return question_for_card(card_id)
    except ValueError as exc:
        raise _quiz_public_error(exc) from exc


@study_router.post("/cards/{card_id}/answer")
def api_study_answer(card_id: str, request: QuizAnswerRequest) -> dict:
    try:
        return {"attempt": submit_answer(card_id, request.question_revision, request.answer, request.idempotency_key)}
    except ValueError as exc:
        raise _quiz_public_error(exc) from exc


@study_router.post("/cards/{card_id}/review")
def api_study_review(card_id: str, request: StudyReviewRequest) -> dict:
    try:
        card = review_card(card_id, request.rating, request.idempotency_key)
    except ValueError as exc:
        code = str(exc)
        status = 404 if code == "card_not_found" else (409 if code == "study_plan_paused" else 422)
        message = "学习计划已暂停，请恢复计划后再复习。" if code == "study_plan_paused" else "记忆卡片不存在、已暂停或评分无效。"
        raise HTTPException(status_code=status, detail={"code": code, "message": message}) from exc
    return {"card": card.model_dump(mode="json")}


@study_router.get("/community/settings")
def api_community_settings() -> dict:
    return community_settings()


@study_router.put("/community/settings")
def api_update_community_settings(payload: dict | None = Body(default=None)) -> dict:
    body = payload or {}
    if "enabled" not in body or not isinstance(body.get("enabled"), bool):
        raise HTTPException(
            status_code=422,
            detail={"code": "community_enabled_boolean_required", "message": "请明确选择是否启用社区观点层。"},
        )
    return set_community_enabled(bool(body["enabled"]))


@study_router.delete("/community/data")
def api_clear_all_community_context(confirm: str = "") -> dict:
    if confirm != "delete_all_community_context":
        raise HTTPException(status_code=400, detail={"code": "confirmation_required", "message": "永久删除全部社区观点前需要明确确认。"})
    return {"ok": True, "deleted_count": clear_all_community_context()}


@task_study_router.get("/{task_id}/community-context")
def api_task_community_context(task_id: str, limit: int = 500) -> dict:
    try:
        get_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "task_not_found", "message": "任务不存在。"}) from exc
    return list_community_context(task_id, min(limit, 2000))


@task_study_router.get("/{task_id}/community-context/page")
def api_task_community_page(task_id: str, limit: int = 500, cursor: str = "") -> dict:
    try:
        task = get_task(task_id)
        result = list_community_page(task, limit, cursor)
        # Do not hold the task lock during SQLite waits or acquire it under the community lock.
        if community_page_source(get_task(task_id)) != community_page_source(task):
            raise ValueError("community_page_changed")
        return result
    except FileNotFoundError as exc:
        raise HTTPException(404, {"code": "task_not_found", "message": "任务不存在。"}) from exc
    except ValueError as exc:
        code = str(exc)
        messages = {"community_page_changed": (409, "观点、来源或启用状态已变化，请刷新列表后继续。"),
                    "community_page_unavailable": (503, "本地观点暂时无法读取，请稍后刷新列表。") }
        status, message = messages.get(code, (422, "分页范围无效，请刷新列表。"))
        raise HTTPException(status, {"code": code, "message": message}) from exc


@task_study_router.get("/{task_id}/community-context/export")
def api_export_task_community_context(task_id: str) -> Response:
    api_task_community_context(task_id, limit=1)  # Validate the task before exporting.
    from ..community import COMMUNITY_CONTEXT_MAX_ITEMS_PER_TASK
    result = list_community_context(task_id, COMMUNITY_CONTEXT_MAX_ITEMS_PER_TASK)
    return Response(
        content=json.dumps(result, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=learnnote-community-perspectives.json"},
    )


@task_study_router.get("/{task_id}/community-context/sample")
def api_sample_task_community_context(task_id: str, limit: int = 20, seed: str = "") -> dict:
    try:
        get_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "task_not_found", "message": "任务不存在。"}) from exc
    return sample_community_context(task_id, limit, seed)


task_study_router.include_router(community_capture_router)


@task_study_router.post("/{task_id}/community-context")
def api_add_task_community_context(task_id: str, payload: dict | None = Body(default=None)) -> dict:
    try:
        get_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "task_not_found", "message": "任务不存在。"}) from exc
    body = payload or {}
    raw_items = body.get("items") if isinstance(body.get("items"), list) else []
    try:
        return add_community_context(task_id, raw_items)
    except ValueError as exc:
        code = str(exc)
        messages = {
            "community_context_disabled": "社区观点层默认关闭，请先由用户显式启用。",
            "community_items_required": "至少提供一条评论或弹幕。",
            "community_items_too_many": "单次最多导入 500 条社区内容。",
            "community_content_too_large": "单次社区内容总量过大，请分批导入。",
            "community_storage_quota_exceeded": "本地社区观点存储已达到安全上限，请先清理旧内容。",
            "community_items_invalid": "没有可保存的评论或弹幕。",
        }
        status = 409 if code == "community_context_disabled" else 422
        raise HTTPException(status_code=status, detail={"code": code, "message": messages.get(code, "社区内容无法保存。")}) from exc


@task_study_router.delete("/{task_id}/community-context")
def api_clear_task_community_context(task_id: str, confirm: str = "") -> dict:
    try:
        get_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "task_not_found", "message": "任务不存在。"}) from exc
    if confirm != "clear_community_context":
        raise HTTPException(
            status_code=400,
            detail={"code": "confirmation_required", "message": "清空社区观点前需要明确确认。"},
        )
    return {"ok": True, "task_id": task_id, "deleted_count": clear_community_context(task_id)}


@task_study_router.delete("/{task_id}/community-context/{item_id}")
def api_delete_task_community_item(task_id: str, item_id: str) -> dict:
    try:
        get_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "task_not_found", "message": "任务不存在。"}) from exc
    if not delete_community_item(task_id, item_id):
        raise HTTPException(status_code=404, detail={"code": "community_item_not_found", "message": "这条社区观点不存在。"})
    return {"ok": True, "task_id": task_id, "item_id": item_id, "deleted": True}


def _document_export_response(task_id: str, export_type: str, include_annotations: bool = False) -> Response:
    try:
        task = get_task(task_id)
        note = read_task_note(task_id)
        transcript = read_task_transcript(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "task_not_found", "message": "任务不存在。"}) from exc
    if not note.strip():
        raise HTTPException(status_code=404, detail={"code": "note_not_found", "message": "任务还没有可导出的笔记。"})
    annotations = ""
    if include_annotations:
        from ..personal_notes import annotation_markdown
        annotations = annotation_markdown("task", task_id)
    claim_map = read_json(task_id, "claim_evidence_map.json", {})
    builder = build_docx_export if export_type == "docx" else build_pdf_export
    try:
        artifact = builder(task, note, transcript, annotations=annotations, claim_map=claim_map)
    except DocumentExportUnavailable as exc:
        code = str(exc)
        raise HTTPException(
            status_code=503,
            detail={
                "code": code,
                "message": "文档导出组件尚未安装。",
                "recovery": {
                    "action": "install_backend_requirements",
                    "command": "python -m pip install -r backend/requirements.txt",
                    "retry_endpoint": f"/api/tasks/{task_id}/exports/{export_type}",
                },
            },
        ) from exc
    filename = f"learnnote-{task.id}.{artifact.suffix}"
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"; filename*=UTF-8\'\'{quote(filename)}',
        "X-LearnNote-Export-Schema": str(artifact.schema_version),
        "X-LearnNote-Font": artifact.font_name,
    }
    if artifact.warnings:
        headers["X-LearnNote-Export-Warning"] = ",".join(artifact.warnings)
    return Response(artifact.content, media_type=artifact.media_type, headers=headers)


@task_study_router.get("/{task_id}/exports/docx")
def api_export_docx(task_id: str, include_annotations: bool = False) -> Response:
    return _document_export_response(task_id, "docx", include_annotations)


@task_study_router.get("/{task_id}/exports/pdf")
def api_export_pdf(task_id: str, include_annotations: bool = False) -> Response:
    return _document_export_response(task_id, "pdf", include_annotations)


def _unified_export_inputs(task_id: str, request: UnifiedExportRequest):
    from .notes import requested_export_edition

    options = normalize_export_options(request.options)
    try:
        task = get_task(task_id)
        note = requested_export_edition("task", task_id, request.options)
        if note is None:
            note = read_task_note(task_id)
        transcript = read_task_transcript(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, {"code": "task_not_found", "message": "任务或笔记不存在。"}) from exc
    if not note.strip() and options["include_note"]:
        raise HTTPException(404, {"code": "note_not_found", "message": "任务还没有可导出的笔记。"})
    from ..personal_notes import annotation_markdown
    annotations = request.annotations
    if not annotations and request.options.get("include_annotations", True):
        annotations = annotation_markdown("task", task_id)
    practice = list(request.practice or [])
    if request.space_id and not practice and request.options.get("include_practice", False):
        try:
            practice = list_space_practice(request.space_id)
        except (FileNotFoundError, ValueError, OSError) as exc:
            raise HTTPException(404, {"code": "learning_space_not_found", "message": "学习空间不存在。"}) from exc
    return task, note, transcript, annotations, practice, options


@task_study_router.post("/{task_id}/exports/preview")
def api_unified_export_preview(task_id: str, request: UnifiedExportRequest) -> dict:
    task, note, transcript, annotations, practice, options = _unified_export_inputs(task_id, request)
    artifact = build_html_export(task, note, transcript, annotations=annotations, practice=practice, claim_map=read_json(task_id, "claim_evidence_map.json", {}), export_options=options)
    return {
        "format": request.format,
        "schema_version": artifact.schema_version,
        "html": artifact.content.decode("utf-8"),
        "warnings": artifact.warnings,
        "font": artifact.font_name,
        "options": options,
    }


@task_study_router.post("/{task_id}/exports/{export_format}")
def api_unified_export(task_id: str, export_format: str, request: UnifiedExportRequest) -> Response:
    if export_format not in {"html", "docx", "pdf", "markdown"}:
        raise HTTPException(404, {"code": "unsupported_export_format", "message": "支持 HTML、Word、PDF 或 Markdown。"})
    task, note, transcript, annotations, practice, options = _unified_export_inputs(task_id, request.model_copy(update={"format": export_format}))
    claim_map = read_json(task_id, "claim_evidence_map.json", {})
    try:
        if export_format == "html":
            artifact = build_html_export(task, note, transcript, annotations=annotations, practice=practice, claim_map=claim_map, export_options=options)
        elif export_format == "docx":
            artifact = build_docx_export(task, note, transcript, annotations=annotations, practice=practice, claim_map=claim_map, export_options=options)
        elif export_format == "pdf":
            artifact = build_pdf_export(task, note, transcript, annotations=annotations, practice=practice, claim_map=claim_map, export_options=options)
        else:
            from ..document_exports import sanitize_export_text
            structured = build_structured_export(task, note, transcript, annotations=annotations, practice=practice, claim_map=claim_map, options=options)
            artifact = type("MarkdownArtifact", (), {
                "content": sanitize_export_text(structured["markdown"]),
                "media_type": "text/markdown; charset=utf-8",
                "suffix": "md",
                "font_name": "UTF-8",
                "warnings": structured["warnings"],
                "schema_version": structured["schema_version"],
            })()
            artifact.content = str(artifact.content).encode("utf-8")
    except DocumentExportUnavailable as exc:
        raise HTTPException(503, {"code": str(exc), "message": "导出组件不可用，请检查安装包。"}) from exc
    filename = f"learnnote-{task.id}.{artifact.suffix}"
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"; filename*=UTF-8\'\'{quote(filename)}',
        "X-LearnNote-Export-Schema": str(artifact.schema_version),
        "X-LearnNote-Font": artifact.font_name,
    }
    if artifact.warnings:
        headers["X-LearnNote-Export-Warning"] = ",".join(artifact.warnings)
    return Response(artifact.content, media_type=artifact.media_type, headers=headers)


@study_router.post("/export-presets")
def api_create_export_preset(payload: dict | None = Body(default=None)) -> dict:
    body = payload or {}
    name = str(body.get("name") or "").strip()[:120]
    if not name:
        raise HTTPException(422, {"code": "preset_name_required", "message": "请填写预设名称。"})
    options = normalize_export_options(body.get("options") if isinstance(body.get("options"), dict) else {})
    current = _read_export_preset_records()
    requested_id = str(body.get("id") or "")[:128]
    previous = next((item for item in current if (requested_id and item["id"] == requested_id) or item["name"] == name), None)
    item = {"id": previous["id"] if previous else requested_id or uuid4().hex, "name": name, "options": options, "updated_at": datetime.now(timezone.utc).isoformat()}
    current = [existing for existing in current if existing["id"] != item["id"] and existing["name"] != name] + [item]
    _write_export_preset_records(current)
    return {"preset": item, "presets": current}
