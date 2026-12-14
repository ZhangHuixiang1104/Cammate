"""Creation management API shared by Android and the embedded workspace."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from app.api.deps import require_user
from app.models.schemas import AuthUser
from app.services.community.creation_deletion import delete_many

router = APIRouter(prefix="/agent", tags=["creation-management"])


class DeleteCreations(BaseModel):
    job_ids: list[int] = Field(min_length=1, max_length=100)


@router.delete("/creations/{job_id}")
def delete_creation(job_id: int, user: AuthUser = Depends(require_user)):
    return delete_many(user.id, [job_id])


@router.post("/creations/delete")
def delete_creations(req: DeleteCreations, user: AuthUser = Depends(require_user)):
    return delete_many(user.id, req.job_ids)
