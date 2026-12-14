"""Application orchestration and human confirmation; no model-selected side effects."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from fastapi import HTTPException
from app.core.async_tasks import run_blocking

from app.models.photo_agent import AgentInput, AgentRunView, CreationPlan
from app.models.schemas import CommunityComposeRequest
from app.services.image_validation import validate_image_base64
from . import store, conversations
from .client import ToolCallClient, AgentModelError
from .config import AgentSettings
from .engine import execute, SYSTEM_PROMPT, AgentLimitError
from .tools import PhotoTools

MAX_MODEL_ROUNDS = 5
MAX_TOOL_CALLS = 8
TOTAL_TIMEOUT_SECONDS = 70
logger = logging.getLogger("app.photo_agent")


async def run_agent(
    user_id: int,
    request: AgentInput,
    *,
    model=None,
    tools=None,
    claimed: dict | None = None,
    settings: AgentSettings | None = None,
) -> AgentRunView:
    raw = (
        await run_blocking(validate_image_base64, request.image_base64)
        if request.image_base64
        else b""
    )
    run_id = (
        claimed["id"]
        if claimed
        else await run_blocking(store.create_run, user_id, request.goal, request.image_base64)
    )
    budgets = settings or AgentSettings(
        max_rounds=MAX_MODEL_ROUNDS,
        max_tools=MAX_TOOL_CALLS,
        total_timeout=TOTAL_TIMEOUT_SECONDS,
    )
    trace = []
    token = claimed["claim_token"] if claimed else None
    registry = tools or PhotoTools(user_id, request, raw)
    registry.run_id = run_id

    async def emit(kind: str, data: dict):
        if kind == "tool_finished":
            trace.append(data)
        if claimed:
            alive = await run_blocking(conversations.emit, run_id, token, kind, data)
            if not alive:
                raise asyncio.CancelledError()
        elif kind == "tool_finished":
            await run_blocking(
                store.update_run,
                user_id,
                run_id,
                status="running",
                message="正在分析和准备方案",
                steps=trace,
                plan=registry.plan,
            )

    async def finish(status, message, history=None, plan=None, error_code="", reply=None):
        if claimed:
            await run_blocking(
                conversations.finish,
                user_id,
                run_id,
                token,
                status=status,
                message=message,
                steps=trace,
                history=history or [],
                plan=plan,
                error_code=error_code,
                reply=reply,
            )
        else:
            await run_blocking(
                store.update_run,
                user_id,
                run_id,
                status=status,
                message=message,
                steps=trace,
                plan=plan,
                error_code=error_code,
                reply=reply,
            )

    try:
        async with asyncio.timeout(budgets.total_timeout):
            client = model or ToolCallClient()
            previous = await run_blocking(
                conversations.context,
                user_id,
                claimed.get("conversation_id") if claimed else None,
                run_id,
                budgets,
            )
            outcome = await execute(
                client,
                registry,
                request.goal,
                request.place_tag,
                previous,
                budgets,
                emit,
            )
            await finish(
                "awaiting_confirmation" if outcome.plan else "completed",
                outcome.message,
                outcome.history,
                outcome.plan,
                reply=outcome.reply,
            )
    except asyncio.CancelledError:
        await finish("failed", "运行已取消或服务正在停止", error_code="canceled")
        raise
    except Exception as error:
        code = (
            "timeout"
            if isinstance(error, TimeoutError)
            else (
                "limit_exceeded"
                if isinstance(error, AgentLimitError)
                else getattr(error, "code", "agent_failed")
            )
        )
        messages = {
            "timeout": "处理超时，请稍后重试",
            "limit_exceeded": "助手已达到本次执行预算，请缩小目标后重试",
            "model_configuration": "模型服务尚未配置，请联系管理员",
            "model_rate_limited": "模型服务限流，请稍后重试",
        }
        logger.warning(
            "photo_agent.failed run=%s kind=%s code=%s",
            run_id,
            type(error).__name__,
            code,
        )
        await finish(
            "failed",
            messages.get(code, "助手暂时无法完成，请稍后重试"),
            error_code=code,
        )
    finally:
        await registry.aclose()
    return await run_blocking(store.view_run, user_id, run_id)


def confirm_plan(user_id: int, run_id: str):
    from app.services.community.jobs import create_compose_job, get_creative_job

    row = store.read_run(user_id, run_id)
    job_id = store.existing_job(user_id, run_id)
    if job_id is not None:
        store.mark_submitted(user_id, run_id, job_id)
        return get_creative_job(user_id, job_id)
    if row["expires_at"] <= int(time.time()) or not row["image_base64"]:
        raise HTTPException(410, "agent plan expired; upload the photo again")
    if not row["plan_json"]:
        raise HTTPException(409, "no confirmable agent plan")
    # Reservation and the latest-plan check share one transaction. A concurrent
    # follow-up cannot obsolete this plan while its task is being submitted.
    if row.get("conversation_id"):
        store.reserve_confirmation(user_id, run_id)
    elif row["status"] != "awaiting_confirmation":
        raise HTTPException(409, "no confirmable agent plan")
    plan = CreationPlan.model_validate_json(row["plan_json"])
    try:
        scene = {"reference_post_id": plan.reference_post_id}
        if plan.private_reference_id:
            import base64
            from app.services.reference_library.media import read

            raw, _ = read(user_id, plan.private_reference_id, "original")
            scene = {"reference_image_base64": base64.b64encode(raw).decode()}
        job = create_compose_job(
            user_id,
            CommunityComposeRequest(
                **scene,
                person_image_base64=row["image_base64"],
                require_cloud=os.getenv("PHOTO_AGENT_DEMO", "false") != "true",
                creative_prompt="\n".join([plan.title, plan.rationale, *plan.steps])[:4000],
            ),
            agent_run_id=run_id,
        )
        store.mark_submitted(user_id, run_id, job.job_id)
        return job
    except Exception:
        # The durable unique job link is the recovery source if creation succeeded.
        if row.get("conversation_id") and store.existing_job(user_id, run_id) is None:
            store.release_confirmation(user_id, run_id)
        raise
