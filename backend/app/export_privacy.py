"""I/O-free policy for shareable learning content and URL/credential redaction."""

import ipaddress
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


_RAW_URL_RE = re.compile(r"https?://[^\s<>\]\[\"']+", re.IGNORECASE)
_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?im)\b(cookie|set-cookie|authorization|proxy-authorization|password|secret|"
    r"access[_-]?token|refresh[_-]?token|auth[_-]?token|session(?:id)?|api[_-]?key)"
    r"\b(\s*[:=]\s*)[^\r\n]*"
)
_BEARER_RE = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+")
_SAFE_URL_QUERY_KEYS = {"v", "p", "list", "index", "t", "start", "page", "bvid", "aid", "cid"}


def safe_hyperlink(value: str) -> str:
    target = str(value or "").strip()
    try:
        parsed = urlsplit(target)
    except ValueError:
        return ""
    try:
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
            return ""
        hostname = parsed.hostname or ""
        lowered = hostname.rstrip(".").lower()
        if lowered in {"localhost", "localhost.localdomain"} or lowered.endswith((".localhost", ".local", ".lan", ".internal", ".home", ".corp")):
            return ""
        try:
            if not ipaddress.ip_address(lowered).is_global:
                return ""
        except ValueError:
            pass
        port = f":{parsed.port}" if parsed.port else ""
        query = [
            (str(key)[:40], str(item)[:200])
            for key, item in parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=100)
            if key.lower() in _SAFE_URL_QUERY_KEYS
        ]
        fragment = parsed.fragment if re.fullmatch(r"(?:t=[0-9hms.,:-]+|page=[0-9]+)", parsed.fragment, re.I) else ""
        return urlunsplit((parsed.scheme.lower(), hostname + port, parsed.path[:1200], urlencode(query), fragment[:120]))[:1600]
    except (TypeError, ValueError):
        return ""


def redact_export_secrets(text: str) -> str:
    """Share the URL and credential policy without rewriting user text or newlines."""
    text = _SECRET_ASSIGNMENT_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", text)
    text = _BEARER_RE.sub(lambda match: f"{match.group(1)} [REDACTED]", text)

    def replace_url(match: re.Match[str]) -> str:
        raw = match.group(0)
        target = raw.rstrip(".,;，。；")
        # A Markdown link's closing parenthesis and the surrounding sentence
        # punctuation belong to the note, not to the URL being redacted.
        if target.endswith(")"):
            excess = max(0, target.count(")") - target.count("("))
            suffix_length = min(len(target) - len(target.rstrip(")")), excess)
            target = target[:len(target) - suffix_length]
        return (safe_hyperlink(target) or "[private URL removed]") + raw[len(target):]

    return _RAW_URL_RE.sub(replace_url, text)


def _fields(names, **children):
    return {**dict.fromkeys(names.split()), **children}


_SEGMENT = _fields("start end text")
_RANGE = _fields("start end original_start original_end")
_FRAME = _fields("timestamp important reasons")
_WINDOW = _fields("id index start end duration frame_count frame_timestamps text transcript_excerpt local_summary "
                  "window_summary visual_summary summary learning_summary key_points summary_points concepts", segments=_SEGMENT)
VISUAL = _fields("task_id title", windows=_WINDOW, frames=_FRAME, important_frames=_FRAME,
                  sampling=_fields("strategy scene_threshold sample_count important_frame_count"))
TRANSCRIPT = _fields("source language full_text warning", segments=_SEGMENT,
                      provenance=_fields("kind verification status original_time_offset", learning_range=_RANGE,
                                         coverage=_fields("complete sampled_seconds requested_seconds sampled_ranges")))
QA = _fields("id created_at skill_id question answer source warning provider model",
              citations=_fields("source label text window_id time_range target_tab source_kind source_id start end"))
_CLAIM = _fields("id claim_id index text status claim_type verification review_required evidence_ids "
                 "candidate_evidence_ids source_ranges", source_span=_fields("start end unit"))
CLAIMS = _fields("schema_version task_id title", claims=_CLAIM,
                  counts=_fields("transcript visual document inference unsupported pending_review"),
                  quality=_fields("review_required claim_count supported_count unsupported_count inference_count "
                                  "direct_count located_only_count pending_review_count coverage_ratio contract"))


def project_fields(value, fields=None):
    """Project trusted study fields recursively; never export local artifact or diagnostic metadata."""
    if isinstance(value, dict):
        return {key: project_fields(item, fields[key]) for key, item in value.items() if fields and key in fields}
    if isinstance(value, (list, tuple)):
        return [project_fields(item, fields) for item in value]
    return redact_export_secrets(value) if isinstance(value, str) else value
