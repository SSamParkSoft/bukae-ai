from typing import Any

from temporalio import activity

from src.platform.runtime_logic import build_planning_result_async


@activity.defn
async def handle_category_selection(payload: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info("category selection signal 수신", extra={"payload": payload})
    return {"accepted": True, "signal": "selectCategory"}


@activity.defn
async def handle_intake_submission(context: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info("planning AI activity 실행(intake)", extra={"project_id": context.get("projectId")})
    return await build_planning_result_async(context, planning_mode="initial", force_ready=False)


@activity.defn
async def handle_planning_message(context: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info("planning AI activity 실행(message)", extra={"project_id": context.get("projectId")})
    latest_messages = list(context.get("messages") or [])
    latest_message = latest_messages[-1] if latest_messages else {}
    message_type = str(latest_message.get("message_type") or "free_text")
    result = await build_planning_result_async(
        context,
        planning_mode="revise" if message_type != "refresh_request" else "refresh",
        force_ready=False,
    )
    return result


@activity.defn
async def handle_brief_revision_request(context: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info("planning AI activity 실행(revision)", extra={"project_id": context.get("projectId")})
    return await build_planning_result_async(context, planning_mode="revise", force_ready=False)
