"""Read-only normalization of diagnostic snapshots from different pipeline stages."""
from __future__ import annotations


_TERMINAL = {"success": "completed", "failed": "failed", "cancelled": "cancelled"}


def project_attempts(metrics: dict, status: str = "", retry_count: int | None = None) -> dict:
    """Close stale running markers only. Do not invent a stage, duration, or timestamp."""
    if not isinstance(metrics, dict) or metrics.get("schema_version") != 2:
        return metrics
    current = metrics.get("current_attempt_id")
    attempts = metrics.get("attempts")
    if not isinstance(current, str) or not current or not isinstance(attempts, list):
        return metrics
    ids = [row.get("attempt_id") for row in attempts if isinstance(row, dict)]
    if not ids or ids[-1] != current or ids.count(current) != 1:
        return metrics
    projected = []
    for row in attempts:
        if isinstance(row, dict) and row.get("status") == "running" and row.get("attempt_id"):
            if row["attempt_id"] != current:
                row = {**row, "status": "interrupted"}
            elif status in _TERMINAL and row.get("retry_count", retry_count) == retry_count:
                row = {**row, "status": _TERMINAL[status]}
        projected.append(row)
    return {**metrics, "attempts": projected}


def project_diagnostics(diagnostics: dict, status: str, retry_count: int) -> dict:
    if not diagnostics:
        return diagnostics
    result = dict(diagnostics)
    if isinstance(result.get("pipeline_metrics"), dict):
        result["pipeline_metrics"] = project_attempts(result["pipeline_metrics"], status, retry_count)
    disabled = result.get("visual_understanding") is False or result.get("visual_pipeline_skipped") is True
    if disabled and result.get("vision_call_status") and result.get("used_vision_llm") is not True \
            and result.get("summary_source") != "vision-llm":
        result["vision_call_status"] = "not_enabled"
    return result
