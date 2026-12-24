"""Local workspace actions for one explicitly reviewed set of derived files."""
import wave

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from .. import config, task_storage

task_storage_router = APIRouter()


class ReclaimTaskStorage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preview_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirm: StrictBool


def _require_workspace(request: Request):
    origin = request.headers.get("origin")
    if (config.PUBLIC_DEPLOYMENT or config.DEPLOYMENT_MODE not in {"local", "desktop"}
            or not request.client or request.client.host not in {"127.0.0.1", "::1", "localhost"}
            or request.url.hostname not in {"127.0.0.1", "::1", "localhost"}
            or origin and origin != f"{request.url.scheme}://{request.url.netloc}"):
        raise HTTPException(403, {"code": "storage_local_only", "message": "请在本机工作台检查临时文件。"})


@task_storage_router.post("/{task_id}/storage/preview")
def preview_task_storage(task_id: str, request: Request):
    _require_workspace(request)
    return task_storage.preview(task_id)


@task_storage_router.post("/{task_id}/storage/reclaim")
def reclaim_task_storage(task_id: str, body: ReclaimTaskStorage, request: Request):
    _require_workspace(request)
    if not body.confirm:
        raise HTTPException(409, {"code": "confirmation_required", "message": "请先查看并确认要移除的文件。"})
    try:
        return task_storage.reclaim(task_id, body.preview_token)
    except (OSError, ValueError, TypeError, wave.Error, EOFError, RecursionError) as exc:
        raise HTTPException(409, {"code": "storage_preview_expired",
                                  "message": "任务或文件已变化，或文件正在使用中。请重新检查临时文件。"}) from exc
