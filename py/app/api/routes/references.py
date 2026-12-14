from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from app.api.deps import require_user
from app.models.schemas import AuthUser
from app.services.reference_library import store, media, planner
from app.services.reference_library.models import ReferenceUpload, PlanRequest, CompareRequest

router = APIRouter(prefix="/references", tags=["photography-references"])


@router.get("/ui", include_in_schema=False)
def reference_ui():
    return FileResponse(
        Path(__file__).resolve().parents[2] / "web/reference.html",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; frame-ancestors 'none'",
        },
    )


@router.get("/assets/{name}", include_in_schema=False)
def reference_asset(name: str):
    if name not in {"app.js", "api.js", "view.js", "detail.js", "history.js", "style.css"}:
        raise HTTPException(404)
    return FileResponse(
        Path(__file__).resolve().parents[2] / "web/reference" / name,
        headers={"Cache-Control": "no-cache"},
    )


@router.get("")
def references(before: int | None = None, user: AuthUser = Depends(require_user)):
    return store.list_owned(user.id, before)


@router.post("", status_code=201)
def upload_reference(req: ReferenceUpload, user: AuthUser = Depends(require_user)):
    return media.upload(user.id, req)


@router.get("/{reference_id}")
def reference(reference_id: int, user: AuthUser = Depends(require_user)):
    return store.detail(user.id, reference_id)


@router.delete("/{reference_id}")
def delete_reference(reference_id: int, user: AuthUser = Depends(require_user)):
    return store.delete(user.id, reference_id)


@router.get("/{reference_id}/image")
def reference_image(
    reference_id: int, variant: str = "preview", user: AuthUser = Depends(require_user)
):
    body, mime = media.read(user.id, reference_id, variant)
    return Response(
        body,
        media_type=mime,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/{reference_id}/plans", status_code=202)
def request_plan(reference_id: int, req: PlanRequest, user: AuthUser = Depends(require_user)):
    return store.request_plans(user.id, reference_id, req)


@router.post("/{reference_id}/compare")
async def compare(reference_id: int, req: CompareRequest, user: AuthUser = Depends(require_user)):
    return await planner.compare(user.id, reference_id, req)
