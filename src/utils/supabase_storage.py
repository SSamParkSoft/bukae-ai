from __future__ import annotations

import asyncio
import ssl
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests

from src.utils.settings import settings


class SupabaseStorageError(RuntimeError):
    pass


@dataclass(frozen=True)
class SupabaseUploadResult:
    bucket: str
    storage_key: str
    signed_url: str
    content_type: str


def is_supabase_storage_configured() -> bool:
    return bool(_base_url() and _service_key() and _bucket())


def upload_file_to_supabase_storage(
    *,
    local_path: Path,
    storage_key: str,
    content_type: str,
) -> SupabaseUploadResult:
    base_url = _base_url()
    service_key = _service_key()
    bucket = _bucket()
    normalized_key = _normalize_storage_key(storage_key)
    if not base_url or not service_key or not bucket:
        raise SupabaseStorageError("Supabase Storage is not configured")
    if not local_path.is_file():
        raise SupabaseStorageError(f"Supabase upload source file does not exist: {local_path}")

    upload_url = f"{base_url}/storage/v1/object/{quote(bucket, safe='')}/{quote(normalized_key, safe='/')}"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": content_type,
        "x-upsert": "true",
    }
    with local_path.open("rb") as file:
        response = requests.post(
            upload_url,
            data=file,
            headers=headers,
            timeout=30,
        )
    if response.status_code >= 400:
        raise SupabaseStorageError(
            f"Supabase upload failed status={response.status_code} body={response.text[:300]}"
        )

    return SupabaseUploadResult(
        bucket=bucket,
        storage_key=normalized_key,
        signed_url=create_supabase_signed_url(storage_key=normalized_key),
        content_type=content_type,
    )


async def upload_file_to_supabase_storage_async(
    *,
    local_path: Path,
    storage_key: str,
    content_type: str,
    timeout_seconds: float = 30.0,
) -> SupabaseUploadResult:
    """Upload an object with cancellable asyncio socket and file I/O.

    The Reference opportunistic thumbnail path cannot leave a requests thread
    alive after its hard deadline. This intentionally does not create a signed
    URL; the private storage key is signed by the owning Backend boundary.
    """

    base_url = _base_url()
    service_key = _service_key()
    bucket = _bucket()
    normalized_key = _normalize_storage_key(storage_key)
    if not base_url or not service_key or not bucket:
        raise SupabaseStorageError("Supabase Storage is not configured")
    if not local_path.is_file():
        raise SupabaseStorageError(f"Supabase upload source file does not exist: {local_path}")

    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise SupabaseStorageError("Supabase URL must include an http(s) host")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    host_header = parsed.netloc.rsplit("@", 1)[-1]
    request_path = (
        f"{parsed.path.rstrip('/')}/storage/v1/object/"
        f"{quote(bucket, safe='')}/{quote(normalized_key, safe='/')}"
    )
    ssl_context = ssl.create_default_context() if parsed.scheme == "https" else None
    writer: asyncio.StreamWriter | None = None

    try:
        async with asyncio.timeout(max(0.001, float(timeout_seconds))):
            reader, writer = await asyncio.open_connection(
                parsed.hostname,
                port,
                ssl=ssl_context,
            )
            content_length = local_path.stat().st_size
            request_headers = (
                f"POST {request_path} HTTP/1.1\r\n"
                f"Host: {host_header}\r\n"
                f"apikey: {service_key}\r\n"
                f"Authorization: Bearer {service_key}\r\n"
                f"Content-Type: {content_type}\r\n"
                f"Content-Length: {content_length}\r\n"
                "x-upsert: true\r\n"
                "Connection: close\r\n"
                "\r\n"
            ).encode("utf-8")
            writer.write(request_headers)
            await writer.drain()
            with local_path.open("rb") as file:
                while True:
                    chunk = file.read(64 * 1024)
                    if not chunk:
                        break
                    writer.write(chunk)
                    await writer.drain()

            status_line = await reader.readline()
            status_parts = status_line.split(maxsplit=2)
            if len(status_parts) < 2:
                raise SupabaseStorageError("Supabase upload returned an invalid HTTP response")
            try:
                status_code = int(status_parts[1])
            except ValueError as exc:
                raise SupabaseStorageError("Supabase upload returned an invalid HTTP status") from exc

            response_headers: dict[str, str] = {}
            while True:
                header_line = await reader.readline()
                if header_line in {b"\r\n", b"\n", b""}:
                    break
                name, separator, value = header_line.partition(b":")
                if separator:
                    response_headers[name.decode("latin-1").strip().lower()] = value.decode("latin-1").strip()
            response_body = await _read_http_response_body(reader, response_headers)
            if status_code >= 400:
                raise SupabaseStorageError(
                    f"Supabase upload failed status={status_code} body={response_body[:300]}"
                )
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except (OSError, asyncio.CancelledError):
                pass

    return SupabaseUploadResult(
        bucket=bucket,
        storage_key=normalized_key,
        signed_url="",
        content_type=content_type,
    )


async def _read_http_response_body(
    reader: asyncio.StreamReader,
    headers: dict[str, str],
) -> str:
    content_length = headers.get("content-length")
    if content_length:
        try:
            body = await reader.readexactly(max(0, int(content_length)))
        except (ValueError, asyncio.IncompleteReadError) as exc:
            raise SupabaseStorageError("Supabase upload response body was incomplete") from exc
        return body.decode("utf-8", errors="replace")
    if headers.get("transfer-encoding", "").lower() == "chunked":
        chunks: list[bytes] = []
        while True:
            size_line = await reader.readline()
            try:
                size = int(size_line.split(b";", 1)[0].strip(), 16)
            except ValueError as exc:
                raise SupabaseStorageError("Supabase upload returned invalid chunked response") from exc
            if size == 0:
                await reader.readline()
                break
            chunks.append(await reader.readexactly(size))
            await reader.readexactly(2)
        return b"".join(chunks).decode("utf-8", errors="replace")
    return (await reader.read(64 * 1024)).decode("utf-8", errors="replace")


def create_supabase_signed_url(*, storage_key: str) -> str:
    base_url = _base_url()
    service_key = _service_key()
    bucket = _bucket()
    normalized_key = _normalize_storage_key(storage_key)
    if not base_url or not service_key or not bucket:
        return ""

    sign_url = f"{base_url}/storage/v1/object/sign/{quote(bucket, safe='')}/{quote(normalized_key, safe='/')}"
    response = requests.post(
        sign_url,
        json={"expiresIn": max(60, int(settings.supabase_signed_url_ttl_seconds or 900))},
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
        },
        timeout=10,
    )
    if response.status_code >= 400:
        raise SupabaseStorageError(
            f"Supabase signed URL creation failed status={response.status_code} body={response.text[:300]}"
        )
    payload = response.json() if response.text else {}
    signed_url = str(payload.get("signedURL") or payload.get("signedUrl") or "")
    if not signed_url:
        return ""
    if signed_url.startswith(("http://", "https://")):
        return signed_url
    return f"{base_url}/storage/v1{signed_url}"


def _base_url() -> str:
    return str(settings.supabase_url or "").strip().rstrip("/")


def _service_key() -> str:
    return str(settings.supabase_service_role_key or settings.supabase_key or "").strip()


def _bucket() -> str:
    return str(settings.supabase_bucket_name or "").strip()


def _normalize_storage_key(storage_key: str) -> str:
    normalized = str(storage_key or "").strip().replace("\\", "/")
    while normalized.startswith("/"):
        normalized = normalized[1:]
    if not normalized or ".." in normalized:
        raise SupabaseStorageError(f"invalid Supabase storage key: {storage_key}")
    return normalized
