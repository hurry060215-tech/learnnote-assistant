"""Step Plan's subscription endpoint is distinct from StepFun's metered API."""

BASE_URL = "https://api.stepfun.com/step_plan/v1"
DEFAULT_MODEL = "step-3.7-flash"


def is_step_plan(base_url: str) -> bool:
    return (base_url or "").strip().rstrip("/") == BASE_URL


def validate_selection(provider: str, base_url: str, model: str | None) -> None:
    if provider == "step-plan" and not is_step_plan(base_url):
        raise ValueError(f"Step Plan 的 OpenAI 兼容服务地址应为 {BASE_URL}。")
    if is_step_plan(base_url) and model is not None and model.strip().casefold() in {"", "step"}:
        raise ValueError(f"请填写完整的 Step Plan 模型 ID，例如 {DEFAULT_MODEL}。")
