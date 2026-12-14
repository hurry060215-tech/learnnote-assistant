from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from . import TASK_SCHEMA_VERSION
from .subtitle_probe import SubtitleProbe


TaskPhase = Literal[
    "queued",
    "detecting",
    "downloading",
    "processing_video",
    "transcribing",
    "extracting_frames",
    "summarizing",
    "completed",
    "cancelling",
    "cancelled",
    "failed",
]
TaskMode = Literal["video", "subtitle_only", "page_text", "download_only", "local", "rerun_from_media", "screen_subtitles"]
CurrentPageTaskMode = Literal["video", "subtitle_only", "page_text", "download_only"]


class ResourceCandidate(BaseModel):
    url: str
    source: str = "unknown"
    kind: str = "unknown"
    mime: str = ""
    score: int = 0
    label: str = ""
    user_selected: bool = False
    is_main_video: bool = False
    playback_match: str = ""
    blob_url: str = ""
    frame_url: str = ""
    page_url: str = ""
    tab_id: int | None = None
    frame_id: int | None = None
    current_time: float | None = None
    duration: float | None = None
    width: int | None = None
    height: int | None = None
    request_type: str = ""
    method: str = ""
    status_code: int | None = None
    content_length: int | None = None
    mse_append_bytes: int | None = None
    mse_append_total_bytes: int | None = None
    mse_append_count: int | None = None
    mse_append_magic: str = ""
    mse_append_mime: str = ""
    mse_append_detected_kind: str = ""
    audio_url: str = ""
    audio_mime: str = ""
    initiator: str = ""
    time_stamp: float | None = None
    resolved_url: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    request_headers: dict[str, str] = Field(default_factory=dict)
    request_body: dict[str, str] = Field(default_factory=dict)


class DrmSignal(BaseModel):
    source: str = "unknown"
    key_system: str = ""
    init_data_type: str = ""
    label: str = ""
    page_url: str = ""
    frame_id: int | None = None
    time_stamp: float | None = None


class BrowserCookie(BaseModel):
    name: str
    value: str
    domain: str = ""
    path: str = "/"
    secure: bool = False
    httpOnly: bool = False
    expirationDate: float | None = None
    partitionKey: dict[str, Any] | None = None


class ScreenSubtitleSettings(BaseModel):
    """Normalized crop coordinates; language is a script filter, not translation."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    crop_left: float = Field(default=0, ge=0, lt=1)
    crop_top: float = Field(default=.74, ge=0, lt=1)
    crop_right: float = Field(default=1, gt=0, le=1)
    crop_bottom: float = Field(default=1, gt=0, le=1)
    interval_seconds: float = Field(default=.5, ge=.25, le=10)
    language: Literal["auto", "zh", "en"] = "auto"

    @model_validator(mode="after")
    def valid_crop(self):
        if self.crop_right <= self.crop_left or self.crop_bottom <= self.crop_top:
            raise ValueError("裁剪右/下边界必须大于左/上边界。")
        return self


class TaskOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_mode: Literal["auto", "subtitles", "text", "visual"] = "auto"
    transcriber: str = "faster-whisper"
    whisper_model: str = "small"
    visual_understanding: bool = True
    local_ocr: bool = False
    ocr_frame_limit: int = Field(default=12, ge=1, le=24)
    screen_subtitles: ScreenSubtitleSettings | None = None
    frame_interval: int = Field(default=20, ge=1, le=600)
    grid_columns: int = Field(default=3, ge=1, le=6)
    grid_rows: int = Field(default=3, ge=1, le=6)
    max_frame_count: int = Field(default=900, ge=60, le=2400)
    frame_extract_batch_size: int = Field(default=12, ge=1, le=32)
    vision_batch_size: int = Field(default=4, ge=1, le=8)
    vision_concurrency: int = Field(default=2, ge=1, le=4)
    resource_budget_mb: int = Field(default=4096, ge=256, le=102400)
    low_resource_mode: bool = False
    note_style: str = "study"
    note_template: str = "standard"
    summary_depth: str = "standard"
    # Questions belong to the independent study space by default.  Keeping
    # this opt-in also makes the legacy task API safe: changing depth never
    # silently adds a quiz to an existing note.
    generate_questions: bool = False
    note_profile_name: str = Field(default="", max_length=80)
    note_profile_prompt: str = Field(default="", max_length=4000)
    note_profile_sections: list[str] = Field(default_factory=list, max_length=16)
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    use_saved_connection: bool = False


    @model_validator(mode="after")
    def explicit_content_mode(self):
        if self.content_mode in {"subtitles", "text"}:
            self.visual_understanding = False
            self.local_ocr = False
        elif self.content_mode == "visual":
            self.visual_understanding = True
        return self


class ActiveVideoInfo(BaseModel):
    src: str = ""
    poster_url: str = ""
    src_object: bool = False
    src_object_type: str = ""
    src_object_track_count: int = 0
    src_object_video_tracks: int = 0
    src_object_audio_tracks: int = 0
    capture_stream_track_count: int = 0
    capture_stream_video_tracks: int = 0
    capture_stream_audio_tracks: int = 0
    audio_decoded_byte_count: int = 0
    has_audio: bool = False
    frame_url: str = ""
    current_time: float = 0
    duration: float = 0
    paused: bool = True
    width: int = 0
    height: int = 0
    frame_id: int | None = None
    label: str = ""
    drm_detected: bool = False
    drm_key_system: str = ""
    encrypted_events: int = 0
    time_stamp: float | None = None


class BrowserSubtitleCue(BaseModel):
    start: float
    end: float
    text: str


class CurrentPageTaskRequest(BaseModel):
    handoff_id: str = Field(
        default="",
        max_length=128,
        pattern=r"^(?:[A-Za-z0-9][A-Za-z0-9._:-]{7,127})?$",
    )
    mode: CurrentPageTaskMode = "video"
    page_url: str
    title: str = ""
    page_text: str = ""
    allow_model_page_context: StrictBool = False
    allow_page_text_fallback: StrictBool = False
    page_preflight_report: dict[str, Any] = Field(default_factory=dict)
    active_video: ActiveVideoInfo | None = None
    browser_subtitles: list[BrowserSubtitleCue] = Field(default_factory=list)
    subtitle_probe: SubtitleProbe | None = None
    extension_version: str = Field(default="", max_length=32, pattern=r"^[0-9.]*$")
    learning_range: dict[str, float] = Field(default_factory=dict)
    resources: list[ResourceCandidate] = Field(default_factory=list)
    drm_detected: bool = False
    drm_signals: list[DrmSignal] = Field(default_factory=list)
    cookies: list[BrowserCookie] = Field(default_factory=list)
    options: TaskOptions = Field(default_factory=TaskOptions)


class SourceInputRequest(BaseModel):
    value: str = Field(min_length=1, max_length=4096)


class MediaPreflightRequest(BaseModel):
    page_url: str = ""
    resource: ResourceCandidate
    cookies: list[BrowserCookie] = Field(default_factory=list)


class PagePreflightRequest(BaseModel):
    page_url: str = ""
    resources: list[ResourceCandidate] = Field(default_factory=list)
    cookies: list[BrowserCookie] = Field(default_factory=list)
    active_video: ActiveVideoInfo | None = None
    drm_detected: bool = False
    probe_limit: int = Field(default=3, ge=0, le=8)


class RerunFromMediaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    options: TaskOptions | None = None


class StorageCleanupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retention_days: int = Field(default=30, ge=1, le=3650)
    keep_recent: int = Field(default=10, ge=0, le=1000)
    dry_run: bool = True


class SelectedOpinionSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    selected_item_ids: list[str] = Field(min_length=1, max_length=20)
    base_url: str = Field(min_length=1, max_length=2048)
    model: str = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def exact_selection(self):
        import re
        if (len(set(self.selected_item_ids)) != len(self.selected_item_ids)
                or any(not re.fullmatch(r"[a-f0-9]{32}", value) for value in self.selected_item_ids)):
            raise ValueError("opinion_selection_invalid")
        return self


class SelectedOpinionPreviewRequest(SelectedOpinionSelection):
    question: str = Field(min_length=1, max_length=1000)


class SelectedOpinionConsent(SelectedOpinionSelection):
    preview_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm_send: StrictBool


class TaskQuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: Literal["note.qa", "note.summary", "study.quiz"] = "note.qa"
    conversation_id: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_-]*$")
    question: str = Field(min_length=1, max_length=1000)
    options: TaskOptions | None = None
    selected_opinions: SelectedOpinionConsent | None = None


class MediaPreflightResult(BaseModel):
    ok: bool = False
    downloadable: bool = False
    strategy: str = ""
    kind: str = ""
    url: str = ""
    resolved_url: str = ""
    code: str = ""
    message: str = ""
    status_code: int | None = None
    content_type: str = ""
    content_disposition: str = ""
    content_length: int | None = None
    bytes_checked: int = 0
    request_header_names: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str


class TranscriptResult(BaseModel):
    language: str = "unknown"
    segments: list[TranscriptSegment] = Field(default_factory=list)
    full_text: str = ""
    source: str = "unknown"
    warning: str = ""
    provenance: dict[str, Any] = Field(default_factory=dict)


class MediaTrackInfo(BaseModel):
    index: int = 0
    type: Literal["video", "audio", "subtitle", "data", "unknown"] = "unknown"
    codec: str = ""
    duration: float = 0
    language: str = ""
    title: str = ""
    width: int | None = None
    height: int | None = None
    channels: int | None = None


class MediaIntegrity(BaseModel):
    status: Literal["ready", "video_only", "audio_only", "no_media", "invalid"] = "invalid"
    probe_backend: str = ""
    provisional: bool = False
    file_size: int = 0
    sha256: str = ""
    duration: float = 0
    container: str = ""
    stream_count: int = 0
    video_stream_count: int = 0
    audio_stream_count: int = 0
    subtitle_stream_count: int = 0
    has_video: bool = False
    has_audio: bool = False
    has_subtitles: bool = False
    video_codec: str = ""
    audio_codec: str = ""
    subtitle_codec: str = ""
    tracks: list[MediaTrackInfo] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SourceIdentity(BaseModel):
    page_url: str = ""
    platform: str = ""
    platform_id: str = ""
    title: str = ""
    resource_fingerprint: str = ""
    media_sha256: str = ""


class SourceEvidence(BaseModel):
    """A stable, user-visible citation anchor shared by video and documents."""

    schema_version: int = 1
    evidence_id: str = Field(default="", max_length=128)
    source_type: Literal["video", "pdf", "markdown", "webpage", "task"] = "task"
    title: str = Field(default="", max_length=500)
    source_uri: str = Field(default="", max_length=2000)
    locator: str = Field(default="", max_length=500)
    text: str = Field(default="", max_length=2_000_000)
    task_id: str = Field(default="", max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)


class StudyCard(BaseModel):
    schema_version: int = 1
    algorithm: str = "fsrs-6.3.2"
    card_id: str = ""
    front: str = Field(min_length=1, max_length=1000)
    back: str = Field(min_length=1, max_length=4000)
    source_evidence_ids: list[str] = Field(default_factory=list, max_length=8)
    status: Literal["proposed", "active", "suspended", "deleted"] = "proposed"
    due_at: str = ""
    stability: float = Field(default=1.0, ge=0, le=36500, allow_inf_nan=False)
    difficulty: float = Field(default=5.0, ge=1, le=10, allow_inf_nan=False)
    fsrs_state: str = "Learning"
    step: int | None = 0
    position: int = 0
    reps: int = Field(default=0, ge=0, le=10_000_000)
    lapses: int = Field(default=0, ge=0, le=10_000_000)
    last_reviewed_at: str = ""


class StudyReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Literal[1, 2, 3, 4]
    idempotency_key: str = Field(default="", max_length=128, pattern=r"^[A-Za-z0-9._:-]*$")


class StudyCardStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["active", "suspended", "deleted"]


class StudyCardPositionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: int = Field(ge=0, le=1000000)


class StudyPlan(BaseModel):
    schema_version: int = 1
    plan_id: str = "default"
    title: str = "本地学习计划"
    daily_target: int = Field(default=10, ge=1, le=200)
    paused: bool = False
    timezone: str = "UTC"
    timezone_initialized: bool = False
    created_at: str = ""
    updated_at: str = ""


class StudyPlanUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="本地学习计划", max_length=120)
    daily_target: int = Field(default=10, ge=1, le=200)
    paused: bool = False
    timezone: str | None = Field(default=None, max_length=100)


class EvidenceGate(BaseModel):
    name: str
    passed: bool = False
    status: Literal["passed", "failed", "skipped"] = "failed"
    detail: str = ""


class EvidenceCoverage(BaseModel):
    status: Literal["ready", "blocked", "not_checked"] = "not_checked"
    can_summarize: bool = False
    transcript_source: str = ""
    transcript_char_count: int = 0
    transcript_covered_seconds: float = 0
    transcript_coverage_ratio: float = 0
    checkpoint_count: int = 0
    matched_transcript_checkpoints: int = 0
    matched_visual_checkpoints: int = 0
    timeline_consistency_ratio: float = 0
    visual_coverage_ratio: float = 0
    platform_subtitle_coverage_ratio: float = 0
    local_transcription_coverage_ratio: float = 0
    visual_frame_count: int = 0
    gates: list[EvidenceGate] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)


class FrameSample(BaseModel):
    path: str
    url: str = ""
    timestamp: float
    reasons: list[str] = Field(default_factory=list)
    important: bool = False
    sha256: str = ""


class FrameGrid(BaseModel):
    path: str
    url: str
    start: float
    end: float
    frame_count: int
    frame_timestamps: list[float] = Field(default_factory=list)
    frame_paths: list[str] = Field(default_factory=list)
    important_frame_paths: list[str] = Field(default_factory=list)


class VisualWindow(BaseModel):
    id: str
    index: int
    start: float
    end: float
    duration: float = 0
    frame_count: int
    frame_timestamps: list[float] = Field(default_factory=list)
    grid_url: str
    grid_path: str = ""
    transcript_excerpt: str = ""
    local_summary: str = ""
    window_summary: str = ""
    visual_summary: str = ""
    summary: str = ""
    learning_summary: str = ""
    key_points: list[str] = Field(default_factory=list)
    summary_points: list[str] = Field(default_factory=list)
    concepts: list[str] = Field(default_factory=list)
    segments: list[TranscriptSegment] = Field(default_factory=list)


class DownloadAttempt(BaseModel):
    strategy: str
    url: str = ""
    source: str = ""
    kind: str = ""
    score: int = 0
    status: Literal["success", "failed", "skipped"] = "failed"
    code: str = ""
    message: str = ""
    output_path: str = ""
    bytes_downloaded: int | None = None
    status_code: int | None = None
    content_length: int | None = None
    mime: str = ""
    resolved_url: str = ""
    request_header_names: list[str] = Field(default_factory=list)
    companion_audio_url: str = ""
    companion_audio_mime: str = ""


class TaskCancellationReceipt(BaseModel):
    """The last committed cancellation, retained across a same-ID retry."""
    generation: str = ""
    operation_id: str = Field(default="", max_length=128)
    requested_at: str = ""
    queued_cancelled_at: str = ""
    dispatch_prevented_at: str = ""
    recovery_stopped_at: str = ""
    acknowledged_at: str = ""


class TaskRecord(BaseModel):
    schema_version: int = Field(default=TASK_SCHEMA_VERSION, ge=1)
    id: str
    handoff_id: str = ""
    source_type: Literal["current_page", "local", "page_text"]
    mode: TaskMode = "video"
    title: str
    page_url: str = ""
    source_identity: SourceIdentity = Field(default_factory=SourceIdentity)
    phase: TaskPhase = "queued"
    status: Literal["queued", "running", "cancelling", "cancelled", "success", "failed"] = "queued"
    progress: int = 0
    message: str = "Queued"
    awaiting_confirmation: bool = False
    error_code: str = ""
    error_detail: str = ""
    failed_phase: str = ""
    retry_count: int = 0
    control_generation: str = ""
    control_retry_count: int = -1
    cancellation_receipt: TaskCancellationReceipt = Field(default_factory=TaskCancellationReceipt)
    checkpoint: str = ""
    screen_subtitles_media_sha256: str = Field(default="", pattern=r"^(?:[a-f0-9]{64})?$")
    checkpoint_updated_at: str = ""
    cancel_requested: bool = False
    cancel_requested_at: str = ""
    cancelled_at: str = ""
    source_task_id: str = ""
    source_media_path: str = ""
    learning_range: dict[str, float] = Field(default_factory=dict)
    created_at: str
    updated_at: str
    options: TaskOptions = Field(default_factory=TaskOptions)
    selected_resource: ResourceCandidate | None = None
    download_attempts: list[DownloadAttempt] = Field(default_factory=list)
    cookie_summary: dict[str, Any] = Field(default_factory=dict)
    drm_detected: bool = False
    drm_signals: list[DrmSignal] = Field(default_factory=list)
    active_video: ActiveVideoInfo | None = None
    browser_subtitles: list[BrowserSubtitleCue] = Field(default_factory=list)
    subtitle_probe: SubtitleProbe | None = None
    extension_version: str = Field(default="", max_length=32, pattern=r"^[0-9.]*$")
    media_path: str = ""
    audio_path: str = ""
    subtitle_path: str = ""
    transcript_path: str = ""
    visual_index_path: str = ""
    media_integrity_path: str = ""
    media_integrity: MediaIntegrity = Field(default_factory=MediaIntegrity)
    handoff_integrity: MediaIntegrity = Field(default_factory=MediaIntegrity)
    evidence_coverage_path: str = ""
    evidence_coverage: EvidenceCoverage = Field(default_factory=EvidenceCoverage)
    note_path: str = ""
    summary_source: str = ""
    summary_warning: str = ""
    summary_diagnostics_path: str = ""
    summary_diagnostics: dict[str, Any] = Field(default_factory=dict)
    resource_inventory_path: str = ""
    resource_usage_path: str = ""
    page_preflight_report_path: str = ""
    frame_grids: list[FrameGrid] = Field(default_factory=list)
    visual_windows: list[VisualWindow] = Field(default_factory=list)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def model_dump_jsonable(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")
