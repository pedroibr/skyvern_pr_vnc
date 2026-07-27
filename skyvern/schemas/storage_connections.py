from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StorageProvider(StrEnum):
    CLOUDFLARE_R2 = "cloudflare_r2"
    S3_COMPATIBLE = "s3_compatible"


class DownloadStatus(StrEnum):
    PENDING = "pending"
    UPLOADING = "uploading"
    READY = "ready"
    FAILED = "failed"


def _normalize_endpoint_url(endpoint_url: str) -> str:
    value = endpoint_url.strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("endpoint_url must be a valid HTTP or HTTPS URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("endpoint_url cannot contain credentials, query parameters, or fragments")
    return value


def _normalize_key_prefix(key_prefix: str | None) -> str | None:
    if not key_prefix:
        return None
    normalized = key_prefix.strip().strip("/")
    if not normalized:
        return None
    if normalized.startswith(".") or ".." in normalized.split("/"):
        raise ValueError("key_prefix cannot contain relative path segments")
    return normalized


class CreateStorageConnectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    provider: StorageProvider = StorageProvider.CLOUDFLARE_R2
    bucket_name: str = Field(min_length=1, max_length=255)
    endpoint_url: str
    region: str = Field(default="auto", min_length=1, max_length=64)
    key_prefix: str | None = Field(default=None, max_length=512)
    access_key_id: str = Field(min_length=1, max_length=512)
    secret_access_key: str = Field(min_length=1, max_length=4096)
    presigned_url_ttl_seconds: int = Field(default=900, ge=60, le=604_800)
    is_default: bool = False

    @field_validator("name", "bucket_name", "region", "access_key_id", "secret_access_key")
    @classmethod
    def strip_required_strings(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("value cannot be empty")
        return stripped

    @field_validator("endpoint_url")
    @classmethod
    def validate_endpoint_url(cls, value: str) -> str:
        return _normalize_endpoint_url(value)

    @field_validator("key_prefix")
    @classmethod
    def validate_key_prefix(cls, value: str | None) -> str | None:
        return _normalize_key_prefix(value)


class UpdateStorageConnectionRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    provider: StorageProvider | None = None
    bucket_name: str | None = Field(default=None, min_length=1, max_length=255)
    endpoint_url: str | None = None
    region: str | None = Field(default=None, min_length=1, max_length=64)
    key_prefix: str | None = Field(default=None, max_length=512)
    access_key_id: str | None = Field(default=None, min_length=1, max_length=512)
    secret_access_key: str | None = Field(default=None, min_length=1, max_length=4096)
    presigned_url_ttl_seconds: int | None = Field(default=None, ge=60, le=604_800)
    is_default: bool | None = None

    @field_validator("name", "bucket_name", "region", "access_key_id", "secret_access_key")
    @classmethod
    def strip_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("value cannot be empty")
        return stripped

    @field_validator("endpoint_url")
    @classmethod
    def validate_endpoint_url(cls, value: str | None) -> str | None:
        return _normalize_endpoint_url(value) if value is not None else None

    @field_validator("key_prefix")
    @classmethod
    def validate_key_prefix(cls, value: str | None) -> str | None:
        return _normalize_key_prefix(value)


class StorageConnectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    storage_connection_id: str
    organization_id: str
    name: str
    provider: StorageProvider
    bucket_name: str
    endpoint_url: str
    region: str
    key_prefix: str | None = None
    access_key_id_hint: str
    has_secret_access_key: bool = True
    presigned_url_ttl_seconds: int
    is_default: bool
    last_tested_at: datetime | None = None
    last_test_error: str | None = None
    created_at: datetime
    modified_at: datetime
    deleted_at: datetime | None = None


class TestStorageConnectionResponse(BaseModel):
    storage_connection_id: str
    status: str
    tested_at: datetime
    error: str | None = None


class BrowserSessionDownloadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    download_id: str
    browser_session_id: str
    storage_connection_id: str
    filename: str | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    status: DownloadStatus
    error: str | None = None
    download_url: str | None = None
    expires_at: datetime | None = None
    created_at: datetime
    completed_at: datetime | None = None
