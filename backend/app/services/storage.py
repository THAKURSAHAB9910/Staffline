import hashlib
import logging
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi import HTTPException, UploadFile, status
from fastapi.responses import FileResponse, Response

from app.config import get_settings

logger = logging.getLogger("staffline.storage")

ALLOWED_CONTENT_TYPES: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "text/plain": ".txt",
}

ALLOWED_POLICY_CONTENT_TYPES: dict[str, str] = {
    "application/pdf": ".pdf",
    "text/plain": ".txt",
}

_STORAGE_TIMEOUT_SECONDS = 20.0


@dataclass(frozen=True)
class StoredDocument:
    original_name: str
    storage_key: str
    content_type: str
    size_bytes: int
    sha256: str


def _safe_object_key(storage_key: str) -> str:
    # Restrict keys to a single flat filename segment (no path traversal or PII)
    return Path(storage_key).name


def _supabase_headers() -> dict[str, str]:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase private storage is not configured on the server.",
        )
    return {
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "apikey": settings.supabase_service_role_key,
    }


def _supabase_object_url(storage_key: str) -> str:
    settings = get_settings()
    base = (settings.supabase_url or "").rstrip("/")
    bucket = settings.supabase_storage_bucket.strip("/")
    safe_key = _safe_object_key(storage_key)
    return f"{base}/storage/v1/object/{bucket}/{safe_key}"


def _supabase_put_bytes(storage_key: str, content_type: str, raw_bytes: bytes) -> None:
    url = _supabase_object_url(storage_key)
    headers = {
        **_supabase_headers(),
        "Content-Type": content_type,
        "x-upsert": "false",
    }
    try:
        with httpx.Client(timeout=_STORAGE_TIMEOUT_SECONDS) as client:
            resp = client.post(url, headers=headers, content=raw_bytes)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Private storage upload timed out.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.warning("Supabase storage upload error: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Private storage service is temporarily unavailable.",
        ) from exc

    lower_body = resp.text.lower()
    if resp.status_code == 507 or "quota" in lower_body or "insufficient" in lower_body:
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
            detail="Private storage quota exhausted.",
        )
    if (
        resp.status_code == 413
        or "maximum allowed size" in lower_body
        or "entity too large" in lower_body
    ):
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Uploaded document exceeds the storage bucket file-size limit.",
        )
    if resp.status_code in {401, 403}:
        logger.warning("Supabase storage auth/permission error (%s).", resp.status_code)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Private storage authentication or permission failed.",
        )
    if resp.status_code == 404 or "bucket not found" in lower_body:
        logger.warning("Supabase storage bucket missing (%s).", resp.status_code)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Configured private storage bucket is unavailable.",
        )
    if resp.status_code >= 500:
        logger.warning("Supabase storage service error (%s).", resp.status_code)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Private storage service is temporarily unavailable.",
        )
    if resp.status_code >= 400:
        logger.warning("Supabase storage upload rejected (%s).", resp.status_code)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to persist private document to cloud storage.",
        )


def _supabase_get_bytes(storage_key: str) -> bytes:
    url = _supabase_object_url(storage_key)
    try:
        with httpx.Client(timeout=_STORAGE_TIMEOUT_SECONDS) as client:
            resp = client.get(url, headers=_supabase_headers())
    except httpx.HTTPError as exc:
        logger.warning("Supabase storage download error: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Private storage service is temporarily unavailable.",
        ) from exc

    if resp.status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source document file not found in private storage.",
        )
    if resp.status_code in {401, 403}:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Private storage authentication or permission failed.",
        )
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to retrieve private document from cloud storage.",
        )
    return resp.content


def check_storage_readiness() -> str:
    settings = get_settings()
    if settings.storage_backend.strip().lower() != "supabase":
        try:
            settings.upload_path.mkdir(parents=True, exist_ok=True)
            return "ok"
        except OSError:
            return "degraded:local_unwritable"

    if not settings.supabase_url or not settings.supabase_service_role_key:
        return "degraded:misconfigured"

    base = settings.supabase_url.rstrip("/")
    bucket = settings.supabase_storage_bucket.strip("/")
    url = f"{base}/storage/v1/bucket/{bucket}"
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(url, headers=_supabase_headers())
        if resp.status_code == 200:
            return "ok"
        if resp.status_code == 404:
            return "degraded:bucket_missing"
        if resp.status_code in {401, 403}:
            return "degraded:auth_failed"
        return f"degraded:http_{resp.status_code}"
    except httpx.HTTPError:
        return "degraded:unreachable"


def _supabase_delete_object(storage_key: str) -> None:
    url = _supabase_object_url(storage_key)
    try:
        with httpx.Client(timeout=_STORAGE_TIMEOUT_SECONDS) as client:
            client.delete(url, headers=_supabase_headers())
    except httpx.HTTPError as exc:
        logger.warning("Supabase storage delete error (%s): %s", storage_key, type(exc).__name__)


def _validate_file_content(content_type: str, raw_bytes: bytes) -> None:
    if content_type == "application/pdf":
        if not raw_bytes.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File content does not match PDF signature.",
            )
    elif content_type == "image/png":
        if not raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File content does not match PNG signature.",
            )
    elif content_type == "image/jpeg":
        if not raw_bytes.startswith(b"\xff\xd8\xff"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File content does not match JPEG signature.",
            )
    elif content_type == "text/plain":
        if b"\x00" in raw_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Text document contains binary NUL bytes.",
            )
        try:
            raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Text document must be valid UTF-8.",
            ) from exc


async def save_private_document(
    file: UploadFile,
    *,
    allowed_types: dict[str, str] | None = None,
) -> StoredDocument:
    settings = get_settings()
    permitted = allowed_types or ALLOWED_CONTENT_TYPES
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type not in permitted:
        allowed_labels = ", ".join(sorted({ext.lstrip(".").upper() for ext in permitted.values()}))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported document type. Allowed types: {allowed_labels}.",
        )

    raw_bytes = await file.read()
    size_bytes = len(raw_bytes)
    if size_bytes == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded document is empty.",
        )
    if size_bytes > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Uploaded document exceeds maximum allowed size of {settings.max_upload_bytes} bytes.",
        )
    _validate_file_content(content_type, raw_bytes)

    ext = permitted[content_type]
    storage_key = f"{uuid4().hex}{ext}"

    if settings.storage_backend.strip().lower() == "supabase":
        _supabase_put_bytes(storage_key, content_type, raw_bytes)
    else:
        upload_dir = settings.upload_path
        upload_dir.mkdir(parents=True, exist_ok=True)
        target_path = (upload_dir / storage_key).resolve()
        if target_path.parent != upload_dir:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage path."
            )
        target_path.write_bytes(raw_bytes)

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    original_name = Path(file.filename or f"document{ext}").name[:255]

    return StoredDocument(
        original_name=original_name,
        storage_key=storage_key,
        content_type=content_type,
        size_bytes=size_bytes,
        sha256=sha256,
    )


def resolve_private_document(storage_key: str) -> Path:
    settings = get_settings()
    upload_dir = settings.upload_path
    candidate = (upload_dir / _safe_object_key(storage_key)).resolve()
    if candidate.parent != upload_dir or not candidate.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source document file not found in private storage.",
        )
    return candidate


def read_private_document_bytes(storage_key: str) -> bytes:
    settings = get_settings()
    if settings.storage_backend.strip().lower() == "supabase":
        return _supabase_get_bytes(storage_key)
    return resolve_private_document(storage_key).read_bytes()


def build_private_download_response(
    storage_key: str,
    *,
    filename: str,
    content_type: str | None,
) -> Response:
    settings = get_settings()
    safe_filename = Path(filename or "document").name.replace('"', "")
    media_type = content_type or "application/octet-stream"
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox",
        "Cache-Control": "no-store",
    }
    if settings.storage_backend.strip().lower() == "supabase":
        data = _supabase_get_bytes(storage_key)
        headers["Content-Disposition"] = f'attachment; filename="{safe_filename}"'
        return Response(content=data, media_type=media_type, headers=headers)

    file_path = resolve_private_document(storage_key)
    return FileResponse(
        path=file_path,
        media_type=media_type,
        filename=safe_filename,
        headers=headers,
    )


@contextmanager
def temporary_local_file(storage_key: str) -> Iterator[Path]:
    """Yield a local Path for text extraction regardless of storage backend."""
    settings = get_settings()
    if settings.storage_backend.strip().lower() != "supabase":
        yield resolve_private_document(storage_key)
        return

    raw_bytes = _supabase_get_bytes(storage_key)
    suffix = Path(_safe_object_key(storage_key)).suffix or ".bin"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
        tmp.write(raw_bytes)
        tmp.flush()
        yield Path(tmp.name)


def delete_private_document(storage_key: str | None) -> None:
    if not storage_key:
        return
    settings = get_settings()
    if settings.storage_backend.strip().lower() == "supabase":
        _supabase_delete_object(storage_key)
        return
    upload_dir = settings.upload_path
    candidate = (upload_dir / _safe_object_key(storage_key)).resolve()
    if candidate.parent == upload_dir and candidate.is_file():
        candidate.unlink(missing_ok=True)
