from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, Request, Query, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse, Response
from starlette.concurrency import run_in_threadpool
from app.api.deps import require_user
from app.models.schemas import AuthUser, CommunityCreativeJobView
from app.models.photo_agent import (
    AgentInput,
    AgentRunView,
    ConfirmPlan,
    ConversationInput,
    TurnInput,
)
from app.services.photo_agent import service, store, conversations
from app.services.image_validation import validate_image_base64

router = APIRouter(prefix="/agent", tags=["photography-agent"])


@router.get("/creations/{job_id}")
def creation_details(job_id: int, user: AuthUser = Depends(require_user)):
    from app.services.community.creation_details import read_creation

    return read_creation(user.id, job_id)


@router.get("/jobs/{job_id}", response_model=CommunityCreativeJobView)
def read_job(job_id: int, user: AuthUser = Depends(require_user)):
    from app.services.community.jobs import get_creative_job

    return get_creative_job(user.id, job_id)


@router.post("/jobs/{job_id}/cancel", response_model=CommunityCreativeJobView)
def cancel_job(job_id: int, user: AuthUser = Depends(require_user)):
    from app.services.community.jobs import cancel_creative_job

    return cancel_creative_job(user.id, job_id)


@router.post("/jobs/{job_id}/retry", response_model=CommunityCreativeJobView)
def retry_job(job_id: int, user: AuthUser = Depends(require_user)):
    from app.services.community.jobs import retry_creative_job

    return retry_creative_job(user.id, job_id)


@router.get("/ui", include_in_schema=False)
@router.get("/login", include_in_schema=False)
def agent_ui():
    return FileResponse(
        Path(__file__).resolve().parents[2] / "web" / "agent.html",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'",
        },
    )


@router.get("/assets/{asset}", include_in_schema=False)
def agent_asset(asset: str):
    scripts = {
        "agent.js",
        "agent.css",
        "app.js",
        "api.js",
        "state.js",
        "stream.js",
        "media.js",
        "views.js",
        "layout.js",
        "view-dom.js",
        "view-conversation.js",
        "view-plan.js",
        "view-task.js",
        "view-answer.js",
        "location.js",
        "view-places.js",
        "creation-manager.js",
        "reference-context.js",
        "session-guard.js",
    }
    styles = {
        "tokens.css",
        "layout.css",
        "conversation.css",
        "plan.css",
        "composer.css",
        "history.css",
        "answer.css",
    }
    if asset not in scripts | styles:
        raise HTTPException(404, "asset not found")
    base = Path(__file__).resolve().parents[2] / "web"
    if asset in {"agent.js", "agent.css"}:
        path = base / asset
    elif asset in styles:
        path = base / "agent" / "styles" / asset
    else:
        path = base / "agent" / asset
    return FileResponse(
        path,
        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/conversations", status_code=201)
def create_conversation(req: ConversationInput, user: AuthUser = Depends(require_user)):
    return conversations.create(user.id, req.title)


@router.get("/conversations")
def list_conversations(user: AuthUser = Depends(require_user)):
    return {"items": conversations.list_owned(user.id)}


@router.get("/conversations/{cid}")
def read_conversation(cid: str, user: AuthUser = Depends(require_user)):
    return conversations.read(user.id, cid)


@router.post("/conversations/{cid}/messages", status_code=202, response_model=AgentRunView)
async def create_turn(
    cid: str, req: TurnInput, request: Request, user: AuthUser = Depends(require_user)
):
    if req.image_base64 is not None:
        await run_in_threadpool(validate_image_base64, req.image_base64)
    runtime = getattr(request.app.state, "agent_runtime", None)
    if runtime is None or not runtime.workers:
        raise HTTPException(503, "agent runtime is not running")
    return await run_in_threadpool(conversations.submit, user.id, cid, req, runtime.settings)


@router.post("/runs", response_model=AgentRunView, status_code=202)
async def create_agent_run(
    req: AgentInput, request: Request, user: AuthUser = Depends(require_user)
) -> AgentRunView:
    # Convenience endpoint creates a single-turn conversation; it uses the same
    # cancellation, lease, SSE and concurrency limits as the conversation API.
    runtime = getattr(request.app.state, "agent_runtime", None)
    if runtime is None or not runtime.workers:
        raise HTTPException(503, "agent runtime is not running")
    if req.image_base64:
        await run_in_threadpool(validate_image_base64, req.image_base64)
    conversation = await run_in_threadpool(conversations.create, user.id, req.goal[:100])
    data = req.model_dump(exclude={"image_base64"})
    if req.image_base64:
        data["image_base64"] = req.image_base64
    turn = TurnInput(**data, request_id=uuid.uuid4().hex)
    return await run_in_threadpool(
        conversations.submit, user.id, conversation["id"], turn, runtime.settings
    )


@router.get("/runs/{run_id}", response_model=AgentRunView)
async def get_agent_run(run_id: str, user: AuthUser = Depends(require_user)) -> AgentRunView:
    return await run_in_threadpool(store.view_run, user.id, run_id)


@router.post("/runs/{run_id}/cancel", response_model=AgentRunView)
def cancel_run(run_id: str, user: AuthUser = Depends(require_user)):
    return conversations.cancel(user.id, run_id)


@router.get("/runs/{run_id}/events")
async def stream_events(
    run_id: str,
    request: Request,
    after: int = Query(default=0, ge=0),
    last_event_id: str | None = Header(default=None),
    user: AuthUser = Depends(require_user),
):
    await run_in_threadpool(store.read_run, user.id, run_id)
    if last_event_id:
        try:
            after = max(after, int(last_event_id))
        except ValueError:
            raise HTTPException(400, "invalid Last-Event-ID")

    async def stream():
        cursor = after
        idle = 0
        while not await request.is_disconnected():
            items = await run_in_threadpool(conversations.events, user.id, run_id, cursor)
            for item in items:
                cursor = item["id"]
                yield f"id: {cursor}\nevent: {item['type']}\ndata: {json.dumps(item['data'],ensure_ascii=False)}\n\n"
                if item["type"] == "done":
                    return
            if not items:
                view = await run_in_threadpool(store.view_run, user.id, run_id)
                if view.status not in ("queued", "running"):
                    yield "event: done\ndata: " + json.dumps({"status": view.status}) + "\n\n"
                    return
            idle += 1
            if idle % 30 == 0:
                yield ": heartbeat\n\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/runs/{run_id}/confirm", response_model=CommunityCreativeJobView)
async def confirm_agent_plan(
    run_id: str, req: ConfirmPlan, user: AuthUser = Depends(require_user)
) -> CommunityCreativeJobView:
    return await run_in_threadpool(service.confirm_plan, user.id, run_id)


@router.get("/conversations/{cid}/photo")
def conversation_photo(cid: str, user: AuthUser = Depends(require_user)):
    from app.services.photo_agent.media import conversation_preview

    return Response(
        conversation_preview(user.id, cid),
        media_type="image/webp",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/runs/{run_id}/photo")
def message_photo(run_id: str, user: AuthUser = Depends(require_user)):
    from app.services.photo_agent.attachments import read

    return Response(
        read(user.id, run_id),
        media_type="image/webp",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


def _creation_photo(user_id, job_id, variant, role, etag):
    from app.services.community.creation_media import read

    body, mime, digest = read(user_id, job_id, variant, role)
    headers = {
        "Cache-Control": "private, no-cache" if variant != "original" else "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "ETag": digest,
        "Vary": "Authorization",
    }
    if variant == "original":
        extension = "png" if mime == "image/png" else "webp" if mime == "image/webp" else "jpg"
        headers["Content-Disposition"] = f'attachment; filename="cammate-{job_id}.{extension}"'
    return (
        Response(status_code=304, headers=headers)
        if etag == digest
        else Response(body, media_type=mime, headers=headers)
    )


@router.get("/jobs/{job_id}/image")
def creation_image(
    job_id: int,
    variant: str = "original",
    user: AuthUser = Depends(require_user),
    if_none_match: str | None = Header(default=None),
):
    return _creation_photo(user.id, job_id, variant, "result", if_none_match)


@router.get("/jobs/{job_id}/inputs/{role}")
def creation_input(
    job_id: int,
    role: str,
    variant: str = "preview",
    user: AuthUser = Depends(require_user),
    if_none_match: str | None = Header(default=None),
):
    return _creation_photo(user.id, job_id, variant, role, if_none_match)
