from __future__ import annotations
from ..token_usage import tracked_completion

import json
import re
import time
import secrets
import threading
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..config import DATA_DIR
from .. import step_plan
from ..update_service import get_preferences as get_update_preferences
from ..update_service import save_preferences as save_update_preferences
from ..update_service import status as update_status
from ..update_service import client_updater_supported, MANUAL_CLIENT_UPDATE
from ..model_route import plan_route
from ..integrations import integration_manifest
from ..models import TaskOptions
from ..storage import atomic_write_text, get_task
from ..summarizer import chat_completion_provider_kwargs, llm_model_supports_vision, llm_provider_name


system_router = APIRouter(tags=["system"])
from .assistant_operations import router as assistant_operations_router
system_router.include_router(assistant_operations_router)
from .assistant_runs import router as assistant_runs_router
system_router.include_router(assistant_runs_router)
_update_intents_lock = threading.Lock()


class UpdateAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    component: Literal["client", "extension"] = "client"
    action: Literal["download", "cancel", "apply"]
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$", max_length=32)


def _update_controller(request: Request):
    from .connections import _local_origin
    from ..config import DEPLOYMENT_MODE
    _local_origin(request, write=True)
    controller = getattr(request.app.state, "desktop_update_api", None)
    if DEPLOYMENT_MODE != "desktop" or controller is None:
        raise HTTPException(403, "需要在本机桌面客户端运行时更新。")
    return controller


@system_router.post("/api/update/intent")
def api_update_intent(request: Request, payload: UpdateAction):
    _update_controller(request)
    if payload.component == "client" and payload.action != "cancel" and not client_updater_supported():
        raise HTTPException(409, MANUAL_CLIENT_UPDATE)
    with _update_intents_lock:
        intents = getattr(request.app.state, "update_intents", {})
        now = time.monotonic()
        intents = {key:value for key,value in intents.items() if value[0] > now}
        if len(intents) >= 16:
            raise HTTPException(429, "更新请求过多，请稍后再试。")
        token = secrets.token_urlsafe(32)
        intents[token] = (now + 90, payload.model_dump())
        request.app.state.update_intents = intents
    return {"token":token}


@system_router.post("/api/update/action")
def api_update_action(request: Request, payload: UpdateAction):
    controller = _update_controller(request)
    if payload.component == "client" and payload.action != "cancel" and not client_updater_supported():
        raise HTTPException(409, MANUAL_CLIENT_UPDATE)
    with _update_intents_lock:
        intent = getattr(request.app.state, "update_intents", {}).pop(request.headers.get("X-LearnNote-Update-Intent", ""), None)
    if not intent or intent[0] <= time.monotonic() or intent[1] != payload.model_dump():
        raise HTTPException(403, "更新操作凭证已失效，请重新点击操作。")
    if payload.action == "cancel":
        return controller.cancel_update_download() if payload.component == "client" else controller.cancel_extension_update_download()
    latest = update_status().get("latest") or {}
    asset = latest.get(payload.component) or {}
    component_version = asset.get("version", latest.get("version")) if payload.component == "extension" else latest.get("version")
    if component_version != payload.version or not asset.get("sha256") or not asset.get("url"):
        raise HTTPException(409, "请重新检查官方版本后再更新。")
    try:
        if payload.action == "download":
            method = controller.start_update_download if payload.component == "client" else controller.start_extension_update_download
            return method(payload.version, asset["url"], asset["sha256"])
        with controller._update_lock:
            state = dict(controller._update_state if payload.component == "client" else controller._extension_update_state)
        if state.get("phase") != "ready" or state.get("version") != payload.version:
            raise HTTPException(409, "更新包尚未准备好。")
        method = controller.apply_update if payload.component == "client" else controller.apply_extension_update
        return method(payload.version, state["path"], asset["sha256"])
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(409, str(exc)) from exc


class UpdatePreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_check: bool = True
    auto_download: bool = True
    last_checked_at: float = Field(default=0, ge=0)


@system_router.get("/api/update/status")
def api_update_status(request: Request, force: bool = False) -> dict:
    from .connections import _local_origin
    from ..config import DEPLOYMENT_MODE
    _local_origin(request)
    result = update_status(force=force)
    controller = getattr(request.app.state, "desktop_update_api", None) if DEPLOYMENT_MODE == "desktop" else None
    result["capabilities"]["desktop_controller"] = controller is not None
    if controller is not None:
        _, extension_version = controller._current_update_versions()
        if extension_version:
            result["current"]["extension_version"] = extension_version
        with controller._update_lock:
            result["download"] = dict(controller._update_state)
            result["extension_download"] = dict(controller._extension_update_state)
    return result


@system_router.post("/api/update/check")
def api_update_check() -> dict:
    return update_status(force=True)


@system_router.get("/api/update/preferences")
def api_get_update_preferences() -> dict:
    return {"ok": True, "preferences": get_update_preferences()}


@system_router.put("/api/update/preferences")
def api_put_update_preferences(payload: UpdatePreferences) -> dict:
    return {"ok": True, "preferences": save_update_preferences(payload.model_dump())}


@system_router.get("/api/model/route")
def api_model_route(content_mode: Literal["auto", "subtitles", "text", "visual"] = "auto", transcriber: str = "faster-whisper", whisper_model: str = "small", visual_understanding: bool = True) -> dict:
    from ..config import LLM_BASE_URL, LLM_MODEL
    from ..local_models import model_status
    from ..model_connections import selected_connection_status
    from ..summarizer import _model_key
    from ..model_capabilities import route_capabilities
    from ..model_route import REMOTE_ASR_NAMES
    from ..transcriber import remote_asr_api_key
    from importlib.util import find_spec
    local_asr = find_spec("faster_whisper") is not None
    try:
        local_model_ready = model_status(whisper_model).get("status") == "ready"
    except Exception:
        local_model_ready = False
    connection = selected_connection_status()
    model = connection.get("model") or {}
    base_url = model.get("base_url") or LLM_BASE_URL
    model_name = model.get("model") or LLM_MODEL
    # Selected metadata already uses execution's endpoint-bound credentials.
    # A default environment key must not revive another selected connection.
    configured = bool(connection.get("configured")) if model else bool(_model_key(TaskOptions()))
    options = TaskOptions(llm_base_url=base_url, llm_model=model_name, content_mode=content_mode,
        transcriber=transcriber, whisper_model=whisper_model, visual_understanding=visual_understanding,
        vision_batch_size=get_preferences()["task_options"]["vision_batch_size"],
        use_saved_connection=bool(model.get("use_saved_connection")))
    # Reuse execution's endpoint-bound credential rule. Loopback alone is not
    # sufficient for the compatible audio client; no key crosses this API.
    asr_configured = bool(remote_asr_api_key(options))
    vision_allowed = llm_model_supports_vision(base_url, model_name)
    return plan_route(
        options,
        local_asr_available=local_asr and local_model_ready,
        model_configured=configured,
        asr_configured=asr_configured,
        vision_configured=bool(configured and vision_allowed),
        capability_catalog=route_capabilities(
            llm_provider_name(base_url), base_url, model_name, configured=configured,
            vision_allowed=vision_allowed, remote_asr=transcriber.strip().lower() in REMOTE_ASR_NAMES,
            local_asr_available=local_asr and local_model_ready,
            asr_configured=asr_configured,
        ),
    )


@system_router.get("/api/local-models/{model}")
def get_local_model(model: str, request: Request):
    from .connections import _local_origin
    from ..local_models import model_status
    _local_origin(request)
    try:
        return model_status(model)
    except ValueError as exc:
        raise HTTPException(422, "请选择 tiny、base、small、medium 或 large-v3。") from exc


@system_router.post("/api/local-models/{model}/prepare", status_code=202)
def prepare_local_model(model: str, request: Request):
    from .connections import _local_origin
    from ..local_models import prepare_model
    _local_origin(request, write=True)
    try:
        return prepare_model(model)
    except ValueError as exc:
        raise HTTPException(422, "不支持的本地模型。") from exc
    except RuntimeError as exc:
        raise HTTPException(409, "已有模型正在下载，请等待完成后再试。") from exc


@system_router.get("/api/model/usage")
def get_model_usage(request: Request) -> dict:
    from .connections import _local_origin
    from ..token_usage import usage_report
    _local_origin(request)
    return usage_report()

TRUSTED_MODEL_API_HOSTS = frozenset({
    "api.openai.com",
    "api.groq.com",
    "generativelanguage.googleapis.com",
    "dashscope.aliyuncs.com",
    "api.deepseek.com",
    "api.moonshot.cn",
    "api.kimi.com",
    "api.xiaomimimo.com",
    "openrouter.ai",
    "api.siliconflow.cn",
    "open.bigmodel.cn",
    "ark.cn-beijing.volces.com",
    "api.minimaxi.com",
    "qianfan.baidubce.com",
})
LOCAL_MODEL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class ModelSetupCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(default="custom", min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")
    base_url: str = Field(min_length=1, max_length=2048)
    model: str = Field(min_length=1, max_length=256)
    api_key: str = Field(default="", max_length=8192)
    use_saved_connection: bool = False
    mode: Literal["chat", "models", "vision"] = "chat"


class ModelConnectionSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(default="custom", min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")
    base_url: str = Field(min_length=1, max_length=2048)
    model: str = Field(min_length=1, max_length=256)
    api_key: str = Field(default="", max_length=8192)
    use_saved_connection: bool = False


@system_router.get("/api/model/connection")
def get_selected_model_connection(request: Request) -> dict:
    from .connections import _local_origin
    from ..model_connections import selected_connection_status
    _local_origin(request)
    return selected_connection_status()


@system_router.put("/api/model/connection")
def put_selected_model_connection(request: Request, payload: ModelConnectionSaveRequest) -> dict:
    from .connections import _local_origin
    from ..model_connections import save_selected_connection
    _local_origin(request, write=True)
    try:
        return save_selected_connection(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, {"code": "model_connection_invalid", "message": str(exc)}) from exc
    except Exception as exc:
        raise HTTPException(503, {"code": "model_connection_save_failed", "message": "未能保存模型设置，请检查资料目录是否可写、系统凭据库是否可用后重试。"}) from exc


@system_router.delete("/api/model/connection")
def delete_selected_model_connection(request: Request) -> dict:
    from .connections import _local_origin
    from ..model_connections import clear_selected_connection
    _local_origin(request, write=True)
    try:
        return clear_selected_connection()
    except Exception as exc:
        raise HTTPException(503, {"code": "model_connection_clear_failed", "message": "未能清除当前连接，请检查系统凭据库是否可用后重试。"}) from exc


def _validated_model_endpoint(base_url: str) -> tuple[str, str, bool]:
    try:
        parsed = urlsplit(base_url.strip())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_model_endpoint", "message": "模型地址格式不正确。"}) from exc
    host = (parsed.hostname or "").lower().rstrip(".")
    local = host in LOCAL_MODEL_HOSTS
    if not host or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise HTTPException(status_code=422, detail={"code": "invalid_model_endpoint", "message": "模型地址不能包含账号、查询参数或片段。"})
    if local:
        if parsed.scheme != "http":
            raise HTTPException(status_code=422, detail={"code": "invalid_local_model_endpoint", "message": "本地模型地址必须使用 http。"})
    elif host == "api.stepfun.com" and not step_plan.is_step_plan(base_url):
        raise HTTPException(status_code=422, detail={"code": "invalid_step_plan_endpoint",
            "message": f"要测试 Step Plan 套餐，请填写完整服务地址 {step_plan.BASE_URL}。"})
    elif parsed.scheme != "https" or (host not in TRUSTED_MODEL_API_HOSTS and not step_plan.is_step_plan(base_url)):
        raise HTTPException(status_code=422, detail={"code": "untrusted_model_endpoint", "message": "测试连接仅允许内置供应商或本机模型地址。"})
    return base_url.strip().rstrip("/"), host, local


def _model_check_failure(exc: Exception, *, mode: str = "chat", step: bool = False) -> tuple[str, str]:
    status = int(getattr(exc, "status_code", 0) or 0)
    if mode == "models" and status in {404, 405, 501}:
        return "model_list_unavailable", "此服务未提供可用的模型列表。可手动填写完整模型 ID，再测试文字连接。"
    if step and status == 403:
        return "step_plan_access_denied", "Step Plan 拒绝本次请求。请核对该 Key 的套餐和模型权限。"
    if step and status == 402:
        return "step_plan_quota", "Step Plan 套餐额度不足。请在阶跃星辰控制台检查套餐状态和剩余额度。"
    if status in {401, 403}:
        return "invalid_api_key", "Key 无效或没有访问这个模型的权限。"
    if status == 404:
        return "model_not_found", "没有找到这个模型，请更换模型名称后重试。"
    if status == 429:
        return "quota_or_rate_limit", "供应商暂时限流或额度不足，请检查账户额度后重试。"
    error_name = type(exc).__name__.lower()
    if "timeout" in error_name:
        return "model_timeout", "连接供应商超时，请检查网络或 Base URL。"
    if "connection" in error_name:
        return "model_connection_failed", "无法连接供应商，请检查网络或 Base URL。"
    return "model_check_failed", "供应商返回了无法完成测试的响应，请检查模型名称和账户权限。"


@system_router.post("/api/model/setup/check")
def check_model_setup(payload: ModelSetupCheckRequest) -> dict:
    base_url, host, local = _validated_model_endpoint(payload.base_url)
    model = payload.model.strip()
    try:
        step_plan.validate_selection(payload.provider, base_url, model if payload.mode != "models" else None)
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "invalid_step_plan_selection", "message": str(exc)}) from exc
    step = step_plan.is_step_plan(base_url)
    from ..model_connections import connected_api_key
    key = payload.api_key.strip() or connected_api_key(TaskOptions(llm_base_url=base_url, use_saved_connection=payload.use_saved_connection))
    if not key and not local:
        return {"ok": False, "code": "missing_api_key", "message": "请先填写 API Key。", "provider": payload.provider, "model": payload.model}
    started = time.monotonic()
    try:
        from openai import OpenAI

        client = OpenAI(api_key=key or "local-no-key", base_url=base_url, timeout=18.0, max_retries=0)
        if payload.mode == "models":
            from ..model_capabilities import model_description
            response = client.models.list()
            model_ids = sorted({
                str(item.id).strip()
                for item in response.data
                if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}", str(getattr(item, "id", "")).strip())
            })[:80]
            return {
                "ok": True,
                "mode": "models",
                "provider": payload.provider,
                "provider_name": llm_provider_name(base_url),
                "model": payload.model,
                "models": model_ids,
                "model_details": [model_description(llm_provider_name(base_url), base_url, name) for name in model_ids],
                "latency_ms": round((time.monotonic() - started) * 1000),
                "message": f"已发现 {len(model_ids)} 个模型。",
            }
        provider_kwargs = chat_completion_provider_kwargs(base_url)
        if step and model == step_plan.DEFAULT_MODEL:
            provider_kwargs["reasoning_effort"] = "low"
        elif not step:
            provider_kwargs["temperature"] = 0
        if payload.mode == "vision":
            import base64
            import io
            from PIL import Image
            from ..model_capabilities import save_image_probe
            picture = Image.new("RGB", (96, 48), "red")
            picture.paste("blue", (48, 0, 96, 48))
            buffer = io.BytesIO()
            picture.save(buffer, format="PNG")
            data_url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
            response = tracked_completion(client, purpose="vision_connection_test", model=model,
                messages=[{"role":"user", "content":[{"type":"text", "text":"Name the left color then the right color. English color names only."}, {"type":"image_url", "image_url":{"url":data_url}}]}], max_tokens=512 if step else 32, **provider_kwargs)
            content = response.choices[0].message.content
            answer = content.strip().lower() if isinstance(content, str) else ""
            passed = bool(re.search(r"\bred\b.*\bblue\b", answer, re.S))
            if passed:
                save_image_probe(base_url, model)
            return {"ok":passed,"mode":"vision","model":payload.model,"supports_vision":passed,"latency_ms":round((time.monotonic()-started)*1000),"message":"图片识别测试通过，已记住此接口与模型的视觉能力。" if passed else "接口接受了请求，但测试图未识别正确，暂不标记为已验证。"}
        response = tracked_completion(client, purpose="connection_test",
            model=model,
            messages=[{"role": "user", "content": "Reply with OK only."}],
            max_tokens=512 if step else 4,
            **provider_kwargs,
        )
        content = response.choices[0].message.content
        if not isinstance(content, str) or not content.strip():
            return {"ok": False, "code": "empty_model_response", "message": "服务已响应，尚未收到最终文本。请核对模型 ID 后重试。", "provider": payload.provider, "model": model}
        return {
            "ok": True,
            "mode": "chat",
            "provider": payload.provider,
            "provider_name": llm_provider_name(base_url),
            "model": payload.model,
            "supports_vision": llm_model_supports_vision(base_url, payload.model),
            "latency_ms": round((time.monotonic() - started) * 1000),
            "message": "短对话验证通过，可以用于 LearnNote。",
        }
    except Exception as exc:
        code, message = _model_check_failure(exc, mode=payload.mode, step=step)
        return {"ok": False, "code": code, "message": message, "provider": payload.provider, "model": payload.model, "host": host}


@system_router.get("/api/integrations/manifest")
def api_integrations_manifest() -> dict:
    return integration_manifest()


@system_router.post("/api/desktop/focus")
def desktop_focus(request: Request, payload: dict | None = Body(default=None)) -> dict:
    body = payload or {}
    task_id = str(body.get("task_id") or "").strip()
    if task_id:
        if len(task_id) != 12 or any(char not in "0123456789abcdef" for char in task_id):
            raise HTTPException(status_code=422, detail={"code": "invalid_task_id", "message": "Invalid task id"})
        try:
            get_task(task_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail={"code": "task_not_found", "message": "Task not found"}) from exc
    callback = getattr(request.app.state, "desktop_focus", None)
    if not callable(callback):
        return {"ok": False, "available": False, "task_id": task_id}
    try:
        callback(body)
    except Exception:
        return {"ok": False, "available": True, "task_id": task_id, "code": "focus_failed"}
    return {"ok": True, "available": True, "focused": True, "task_id": task_id}


@system_router.get("/api/preferences")
def get_preferences() -> dict:
    path = DATA_DIR / "preferences.json"
    if not path.is_file():
        return {"task_options": TaskOptions().model_dump(exclude={"llm_api_key", "llm_base_url", "llm_model"})}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            payload = {}
        options = TaskOptions.model_validate(payload.get("task_options") or {})
    except (OSError, ValueError, ValidationError):
        options = TaskOptions()
    return {"task_options": options.model_dump(exclude={"llm_api_key", "llm_base_url", "llm_model"})}


@system_router.put("/api/preferences")
def put_preferences(payload: dict = Body(...)) -> dict:
    try:
        options = TaskOptions.model_validate(payload.get("task_options") or {})
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid task preferences") from exc
    public_options = options.model_dump(exclude={"llm_api_key", "llm_base_url", "llm_model"})
    atomic_write_text(DATA_DIR / "preferences.json", json.dumps({"task_options": public_options}, ensure_ascii=False, indent=2))
    return {"ok": True, "task_options": public_options}


class AssistantSkillRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1,max_length=1000)
    skill: str = Field(default="auto",max_length=80)
    has_source: bool = False
    previous_skill: str = Field(default="",max_length=80)
    conversation_id: str = Field(default="",max_length=64,pattern=r"^[A-Za-z0-9_-]*$")
    options: TaskOptions | None = None

@system_router.get("/api/assistant/skills")
def assistant_skill_catalog():
    from ..assistant_skills import SKILLS, GUIDES
    from ..skill_cards import skill_card
    return {
        "schema_version": 1,
        "skills": [skill_card(item["id"]) for item in SKILLS],
        "features": [{"name": title, "description": text, "action": action} for _, title, text, action in GUIDES],
        "login_required": False,
    }

@system_router.post("/api/assistant/route")
def assistant_skill_route(request: AssistantSkillRequest):
    from ..assistant_skills import resolve_skill
    try:
        return resolve_skill(request.question,request.skill,request.has_source,request.previous_skill)
    except ValueError as exc:
        raise HTTPException(422,"未知的 Skill，请重新选择。") from exc

@system_router.post("/api/assistant/execute")
def assistant_skill_execute(request: AssistantSkillRequest):
    from ..assistant_skills import execute_global
    try:
        return execute_global(request.skill,request.question,request.options,conversation_id=request.conversation_id)
    except ValueError as exc:
        raise HTTPException(422,"该 Skill 需要先选择来源并使用对应的内容接口。") from exc

@system_router.get("/api/assistant/history")
def assistant_global_history():
    from ..assistant_skills import history
    return {"items":history()}


@system_router.post("/api/assistant/execute/stream")
def assistant_skill_stream(request: AssistantSkillRequest):
    from ..assistant_skills import BY_ID, execute_global
    from ..assistant_stream import assistant_stream_response
    if request.skill not in BY_ID or BY_ID[request.skill]["requires_source"]:
        raise HTTPException(422, "请先选择来源并使用对应的内容接口。")
    return assistant_stream_response(lambda emit, control: execute_global(
        request.skill, request.question, request.options, emit=emit, control=control, conversation_id=request.conversation_id,
    ))


@system_router.get("/api/assistant/outline/{kind}/{source_id}")
def assistant_note_outline(kind: str, source_id: str, revision: str = ""):
    from ..assistant_outline import read_outline
    if kind not in {"task", "material"} or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", source_id):
        raise HTTPException(422, "请先选择有效的笔记或资料。")
    if revision and not re.fullmatch(r"[0-9a-f]{64}", revision):
        raise HTTPException(422, "笔记版本无效，请重新打开。")
    return read_outline(kind, source_id, revision)

@system_router.delete("/api/assistant/history")
def assistant_clear_history(confirm: str=""):
    if confirm!="clear_assistant_history":raise HTTPException(400,"请先确认清空全局对话。")
    from ..assistant_skills import clear_history
    clear_history()
    return {"ok":True}
