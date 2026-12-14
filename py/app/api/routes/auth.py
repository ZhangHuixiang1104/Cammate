from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from app.models.schemas import ProfileUpdate, AvatarUpload
from app.services import profile_service

from app.api.deps import require_user
from app.models.schemas import (
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthResponse,
    AuthUser,
    LogoutResponse,
    UserView,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthResponse)
def register(req: AuthRegisterRequest) -> AuthResponse:
    return auth_service.register(req)


@router.post("/login", response_model=AuthResponse)
def login(req: AuthLoginRequest) -> AuthResponse:
    return auth_service.login(req)


@router.get("/me", response_model=UserView)
def me(current_user: AuthUser = Depends(require_user)) -> UserView:
    return profile_service.read_profile(current_user.id)


@router.patch("/me", response_model=UserView)
def update_me(req: ProfileUpdate, current_user: AuthUser = Depends(require_user)) -> UserView:
    return profile_service.update_profile(current_user.id, req.nickname, req.bio)


@router.post("/me/avatar", response_model=UserView)
def update_avatar(req: AvatarUpload, current_user: AuthUser = Depends(require_user)):
    return profile_service.upload_avatar(current_user.id, req.image_base64)


@router.get("/me/avatar")
def avatar(current_user: AuthUser = Depends(require_user)):
    return Response(profile_service.read_avatar(current_user.id), media_type="image/webp",
        headers={"Cache-Control":"private, no-cache", "X-Content-Type-Options":"nosniff"})


@router.post("/logout", response_model=LogoutResponse)
def logout(current_user: AuthUser = Depends(require_user)) -> LogoutResponse:
    auth_service.logout(current_user.token)
    return LogoutResponse(ok=True)


@router.delete("/me/avatar", response_model=UserView)
def clear_avatar(current_user: AuthUser = Depends(require_user)):
    from app.core.database import open_db
    conn = open_db()
    try:
        conn.execute("UPDATE users SET avatar_path='' WHERE id=?", (current_user.id,))
        conn.commit()
    finally:
        conn.close()
    return profile_service.read_profile(current_user.id)
