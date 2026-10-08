"""Process-owned Gemini client, borrowed by reference analysis engines."""
import asyncio

from google import genai
from google.genai import types

from src.utils.settings import settings

_client: genai.Client | None = None


def initialize_gemini_client() -> None:
    """Construct once at worker startup, before accepting activities."""
    global _client
    if _client is not None:
        raise RuntimeError("Gemini worker client is already initialized")
    http_options = types.HttpOptions(
        timeout=600000,
        retry_options=types.HttpRetryOptions(attempts=0),
    )
    if settings.vertex_ai_enabled:
        _client = genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
            http_options=http_options,
        )
    else:
        _client = genai.Client(api_key=settings.gemini_api_key, http_options=http_options)


def get_gemini_client() -> genai.Client:
    if _client is None:
        raise RuntimeError("Gemini worker client is not initialized")
    return _client


async def close_gemini_client() -> None:
    """Owner calls only after activity and executor shutdown has drained."""
    global _client
    client, _client = _client, None
    if client is not None:
        try:
            client.close()
        finally:
            await client.aio.aclose()


async def shutdown_gemini_client(background_tasks=()) -> None:
    """Finish owner cleanup before propagating repeated shutdown cancellation."""
    async def cleanup():
        for task in background_tasks:
            task.cancel()
        if background_tasks:
            await asyncio.gather(*background_tasks, return_exceptions=True)
        try:
            # asyncio drains from a separate thread; never join executor from itself.
            await asyncio.get_running_loop().shutdown_default_executor()
        finally:
            await close_gemini_client()

    cleanup_task = asyncio.create_task(cleanup())
    cancelled = False
    while not cleanup_task.done():
        try:
            await asyncio.shield(cleanup_task)
        except asyncio.CancelledError:
            cancelled = True
    cleanup_task.result()
    if cancelled:
        raise asyncio.CancelledError()
