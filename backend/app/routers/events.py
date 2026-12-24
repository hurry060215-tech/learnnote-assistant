"""Reconnectable server-sent task progress stream."""

from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from ..observability import read_task_events_after
from ..storage import get_task, task_state_transaction


events_router = APIRouter(prefix="/api/tasks", tags=["events"])
TERMINAL_STATUSES = {"success", "failed", "cancelled"}


def sse_frame(event_id: int, event: str, payload: dict[str, Any]) -> str:
    """Encode one standards-compliant SSE frame using JSON data."""

    safe_event = "".join(character for character in str(event or "task_event") if character.isalnum() or character in {"_", "-"})
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"id: {max(0, int(event_id))}\nevent: {safe_event or 'task_event'}\nretry: 1000\ndata: {body}\n\n"


def _terminal_event_snapshot(task_id: str, cursor: int):
    # A terminal task manifest can become visible before update_task appends its
    # event. Share that writer's cross-process transaction for this final read.
    # Ordinary status reads do not acquire this lease; release before yielding SSE.
    with task_state_transaction():
        task = get_task(task_id)
        events = read_task_events_after(task_id, cursor, 2000)
    return task, events


async def task_event_stream(task_id: str, cursor: int = 0) -> AsyncIterator[str]:
    next_index = max(0, int(cursor))
    idle_ticks = 0
    while True:
        events = read_task_events_after(task_id, next_index, 2000)
        for event_id, item in events:
            next_index = event_id
            idle_ticks = 0
            yield sse_frame(event_id, str(item.get("event") or "task_event"), {**item, "event_id": event_id})

        # A completed task can still have multiple pages waiting for replay.
        # Drain them before emitting terminal, keeping absolute cursor IDs.
        if len(events) == 2000:
            continue

        try:
            task = await asyncio.to_thread(get_task, task_id)
        except FileNotFoundError:
            yield sse_frame(next_index, "task_missing", {"task_id": task_id})
            return
        if task.status in TERMINAL_STATUSES:
            try:
                task, final_events = await asyncio.to_thread(_terminal_event_snapshot, task_id, next_index)
            except FileNotFoundError:
                yield sse_frame(next_index, "task_missing", {"task_id": task_id})
                return
            if final_events:
                for event_id, item in final_events:
                    next_index = event_id
                    idle_ticks = 0
                    yield sse_frame(event_id, str(item.get("event") or "task_event"), {**item, "event_id": event_id})
                # Re-read after yielding: a retry/cancel may have changed state,
                # or another committed page may be waiting behind this one.
                continue
            if task.status in TERMINAL_STATUSES:
                yield sse_frame(next_index, "task_terminal", {
                    "task_id": task.id,
                    "status": task.status,
                    "phase": task.phase,
                    "progress": task.progress,
                    "event_id": next_index,
                })
                return

        idle_ticks += 1
        if idle_ticks >= 20:
            idle_ticks = 0
            yield ": heartbeat\n\n"
        await asyncio.sleep(0.75)


async def _paired_stream(source, check):
    """Do not keep relaying new events after the browser grant is revoked."""
    try:
        async for frame in source:
            if not await asyncio.to_thread(check):
                break
            yield frame
    finally:
        await source.aclose()


@events_router.get("/{task_id}/events/stream")
def api_task_event_stream(
    task_id: str,
    after: int = Query(default=0, ge=0),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    request: Request = None,
) -> StreamingResponse:
    try:
        get_task(task_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Task not found") from exc
    cursor = after
    if last_event_id and last_event_id.isdigit():
        cursor = max(cursor, int(last_event_id))
    source = task_event_stream(task_id, cursor)
    check = getattr(request.state, "check_extension", None) if request else None
    return StreamingResponse(
        _paired_stream(source, check) if check else source,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


__all__ = ["api_task_event_stream", "events_router", "sse_frame", "task_event_stream"]
