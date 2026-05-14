from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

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
