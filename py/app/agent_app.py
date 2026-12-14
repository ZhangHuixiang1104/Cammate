"""Lightweight Agent API/UI entry point; no detector is loaded until a tool needs it."""

from contextlib import asynccontextmanager
import os
from fastapi import FastAPI
from app.api.routes.auth import router as auth_router
from app.api.routes.photo_agent import router as agent_router
from app.api.routes.web_entry import router as web_router
from app.core.database import ensure_db
from app.services.photo_agent.runtime import AgentRuntime


def create_agent_app(runtime: AgentRuntime | None = None):
    @asynccontextmanager
    async def lifespan(app):
        ensure_db()
        app.state.agent_runtime = runtime or AgentRuntime()
        await app.state.agent_runtime.start()
        from app.services.reference_library.runtime import ReferenceRuntime

        app.state.reference_runtime = ReferenceRuntime()
        await app.state.reference_runtime.start()
        try:
            yield
        finally:
            await app.state.reference_runtime.stop()
            await app.state.agent_runtime.stop()
            # Imported lazily so text-only sessions do not load visual models.
            from providers.factory import close_provider

            await close_provider()

    app = FastAPI(title="Cammate Photography Agent", version="1.0.0", lifespan=lifespan)
    app.include_router(auth_router)
    app.include_router(agent_router)
    app.include_router(web_router)
    from app.api.routes.references import router as reference_router
    from app.api.routes.creation_actions import router as creation_router

    app.include_router(reference_router)
    app.include_router(creation_router)

    @app.get("/healthz")
    def health():
        return {
            "status": "ok",
            "service": "cammate-agent",
            "mode": (
                "offline_demo" if os.getenv("PHOTO_AGENT_DEMO") == "true" else "configured_model"
            ),
        }

    return app


app = create_agent_app()
