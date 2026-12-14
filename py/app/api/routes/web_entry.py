"""Human-facing web entry; private data is protected by each API dependency."""
from fastapi import APIRouter
from fastapi.responses import RedirectResponse

router = APIRouter()


@router.get("/", include_in_schema=False)
def web_home():
    return RedirectResponse("/agent/ui", status_code=307)
