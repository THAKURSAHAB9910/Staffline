import hashlib
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status

from app.config import get_settings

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


@dataclass(frozen=True)
class StoredDocument:
    original_name: str
    storage_key: str
    content_type: str
    size_bytes: int
    sha256: str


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

    upload_dir = settings.upload_path
    upload_dir.mkdir(parents=True, exist_ok=True)

    ext = permitted[content_type]
    storage_key = f"{uuid4().hex}{ext}"
    target_path = (upload_dir / storage_key).resolve()
    if target_path.parent != upload_dir:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage path.")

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
    candidate = (upload_dir / Path(storage_key).name).resolve()
    if candidate.parent != upload_dir or not candidate.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source document file not found in private storage.",
        )
    return candidate


def delete_private_document(storage_key: str | None) -> None:
    if not storage_key:
        return
    settings = get_settings()
    upload_dir = settings.upload_path
    candidate = (upload_dir / Path(storage_key).name).resolve()
    if candidate.parent == upload_dir and candidate.is_file():
        candidate.unlink(missing_ok=True)
