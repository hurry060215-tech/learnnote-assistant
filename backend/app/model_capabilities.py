"""Model-specific capabilities; successful image probes are endpoint-scoped."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from .config import DATA_DIR
from .step_plan import DEFAULT_MODEL as STEP_PLAN_MODEL, is_step_plan

_lock = threading.Lock()
_FLASH = {"deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"}
CAPABILITY_SCHEMA_VERSION = 1
CAPABILITY_CATALOG_VERSION = 6


def declared_image_limit(base_url: str, model: str, api: str = "chat.completions") -> dict:
    """A dated official declaration, not a successful provider probe.

    Match the documented endpoint/model/API exactly (apart from a trailing
    slash). Proxies, unlisted aliases and similar names do not inherit limits.
    """
    if (base_url in {"https://api.groq.com/openai/v1", "https://api.groq.com/openai/v1/"}
            and model == "qwen/qwen3.8-27b" and api == "chat.completions"):
        return {"value": 3, "unit": "images_per_request", "status": "declared",
                "source_url": "https://console.groq.com/docs/vision", "checked_on": "2026-10-13",
                "api": api, "model": model, "catalog_version": CAPABILITY_CATALOG_VERSION,
                "detail": "图片上限：官方声明每次最多 3 张（2026-10-13 核对文档，未实测）；仅适用于所选精确端点与型号，尺寸、请求体和上下文限制仍未检查。"}
    if (base_url in {"https://api.deepseek.com", "https://api.deepseek.com/"}
            and model in _FLASH and api == "chat.completions"):
        return {"value": 600, "unit": "images_per_request", "status": "declared",
                "source_url": "https://api-docs.deepseek.com/guides/vision/", "checked_on": "2026-10-16",
                "api": api, "model": model, "served_model_version": "DeepSeek-V4.1-Flash",
                "alias_source_url": "https://api-docs.deepseek.com/quick_start/pricing/",
                "catalog_version": CAPABILITY_CATALOG_VERSION,
                "detail": "图片上限：官方声明每次最多 600 张（2026-10-16 核对，未实测）；两个旧 Flash 名称由当前 Flash 服务。应用自己的帧数和批量预算仍生效；请求体、单图尺寸和上下文限制尚未检查。"}
    return {"value": None, "unit": "images_per_request", "status": "unknown",
            "detail": "图片上限：未知；支持图片不代表已知数量、尺寸或请求体限制。"}


def declared_context_limit(base_url: str, model: str, api: str = "chat.completions") -> dict:
    """Expose dated documentation only; never expand task budgets or probe APIs."""
    if (base_url in {"https://api.deepseek.com", "https://api.deepseek.com/"}
            and model in _FLASH | {"deepseek-v4-pro"} and api == "chat.completions"):
        return {"value": 1048576, "unit": "tokens", "status": "declared",
                "includes_output": True,
                "source_url": "https://api-docs.deepseek.com/api/list-models/",
                "checked_on": "2026-10-16", "api": api, "model": model,
                "served_model_version": "DeepSeek-V4.1-Flash" if model in _FLASH else "DeepSeek-V4-Pro-0813",
                "alias_source_url": "https://api-docs.deepseek.com/quick_start/pricing/",
                "catalog_version": CAPABILITY_CATALOG_VERSION,
                "detail": "上下文上限：官方文档声明 1,048,576 tokens，包含输入与输出（2026-10-16 核对，未实测）；应用自己的材料、帧数与输出预算仍生效，实际请求是否满足限制尚未检查。"}
    return {"value": None, "unit": "tokens", "status": "unknown",
            "detail": "上下文上限：未知；没有此接口与型号的已验证限制。"}


def vision_batch_plan(base_url: str, model: str, requested: int) -> dict:
    limit = declared_image_limit(base_url, model)
    effective = min(requested, limit["value"]) if limit["value"] is not None else requested
    return {"requested_size": requested, "effective_size": effective, "image_limit": limit}


def check_image_count(base_url: str, model: str, messages: list[dict]) -> None:
    """Check the final Chat Completions payload without reading image bytes."""
    limit = declared_image_limit(base_url, model)["value"]
    if limit is None:
        return
    count = sum(1 for message in messages if isinstance(message, dict)
                for item in (message.get("content") if isinstance(message.get("content"), list) else [])
                if isinstance(item, dict) and item.get("type") == "image_url")
    if count > limit:
        raise ValueError("declared_image_limit_exceeded")


def _key(base_url: str, model: str) -> str:
    return hashlib.sha256((base_url.rstrip("/") + "\n" + model).encode()).hexdigest()


def _checks() -> dict:
    try:
        value = json.loads((DATA_DIR / "config" / "model-capability-checks.json").read_text(encoding="utf-8"))
        return {k:v for k,v in value.items() if isinstance(v,dict) and isinstance(v.get("checked_at"),(int,float))} if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def image_probe_verified(base_url: str, model: str) -> bool:
    item = _checks().get(_key(base_url, model), {})
    return isinstance(item, dict) and item.get("vision") is True and 0 <= time.time() - item.get("checked_at", 0) < 7 * 86400


def save_image_probe(base_url: str, model: str) -> None:
    from .storage import atomic_write_text
    with _lock:
        values = _checks()
        values[_key(base_url, model)] = {"vision": True, "checked_at": time.time()}
        values = dict(sorted(values.items(), key=lambda item: item[1].get("checked_at", 0), reverse=True)[:128])
        path = DATA_DIR / "config" / "model-capability-checks.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, json.dumps(values))


def model_description(provider: str, base_url: str, model: str) -> dict:
    verified = image_probe_verified(base_url, model)
    # A provider picker is not proof of which service actually receives data.
    # Scope published capabilities to the documented endpoint and exact IDs;
    # proxies and aliases must retain their own explicit image-probe evidence.
    official = ((provider == "deepseek" and model in _FLASH
                 and base_url in {"https://api.deepseek.com", "https://api.deepseek.com/"})
                or (is_step_plan(base_url) and model == STEP_PLAN_MODEL))
    return {"id": model, "catalog_version": CAPABILITY_CATALOG_VERSION,
            "vision": True if verified or official else None,
            "capability_source": "image_test" if verified else "official_catalog" if official else "unknown",
            "capability_label": "图片识别已实测" if verified else "支持图片 · 官方说明" if official else "视觉能力待测试"}


def route_capabilities(provider: str, base_url: str, model: str, *, configured: bool,
                       vision_allowed: bool, remote_asr: bool, local_asr_available: bool,
                       asr_configured: bool | None = None) -> dict:
    """Version metadata independently of task options; never probe a provider.

    Configuration, runtime compatibility rules and an explicit image test are
    different evidence. A configured compatible API is not a verified model.
    Unknown limits are intentionally not inferred from provider or model names.
    """
    description = model_description(provider, base_url, model)
    asr_configured = configured if asr_configured is None else asr_configured
    vision_status = ("verified" if description["capability_source"] == "image_test" else
                     "declared" if description["vision"] is True else
                     "unsupported" if not vision_allowed else "unknown")
    return {
        "schema_version": CAPABILITY_SCHEMA_VERSION,
        "catalog_version": CAPABILITY_CATALOG_VERSION,
        "text": {"status": "configured" if configured else "not_configured",
                 "detail": "文字：已配置兼容接口；本次未验证模型响应。" if configured else "文字：未配置可用连接；可选择仅提取字幕。"},
        "vision": {"status": vision_status, "source": description["capability_source"],
                   "detail": {"verified": "视觉：此接口与型号的图片测试仍在有效期内。",
                              "declared": "视觉：现有能力目录标注支持图片，本次未测试。",
                              "unsupported": "视觉：现有兼容规则不支持此型号，请选文字路线。",
                              "unknown": "视觉：尚无此接口与型号的有效图片验证；文字连接不代表能读图。"}[vision_status]},
        "asr": {"status": ("unverified" if asr_configured else "not_configured") if remote_asr else
                          ("files_ready" if local_asr_available else "not_ready"),
                "detail": ("ASR：已选择兼容音频接口；尚未验证该服务和转写型号。" if asr_configured else "ASR：兼容音频接口需要 Key，本机地址也不会自动免除；当前未配置可用连接。") if remote_asr else
                          ("ASR：本地组件与权重已就绪；实际转写时仍需加载验证。" if local_asr_available else "ASR：本地组件或模型权重尚未准备完成。")},
        "context_limit": declared_context_limit(base_url, model),
        "image_limit": declared_image_limit(base_url, model),
    }
