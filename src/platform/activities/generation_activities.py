from typing import Any

from temporalio import activity

from src.platform.runtime_logic import build_generation_result_async


@activity.defn
async def handle_brief_approval(payload: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info("brief approval signal 수신", extra={"payload": payload})
    return {"accepted": True, "signal": "approveBrief"}


@activity.defn
async def handle_generation_request(context: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info("generation AI activity 실행", extra={"project_id": context.get("projectId")})
    return await build_generation_result_async(context)
