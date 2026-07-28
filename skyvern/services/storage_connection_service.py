from __future__ import annotations

import base64
import hashlib
import mimetypes
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import structlog
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from skyvern.config import settings
from skyvern.forge import app
from skyvern.forge.sdk.api.aws import AsyncAWSClient
from skyvern.forge.sdk.api.files import calculate_sha256_for_file
from skyvern.forge.sdk.db.id import generate_browser_session_download_id, generate_storage_connection_id
from skyvern.forge.sdk.db.models import (
    BrowserProfileModel,
    BrowserSessionDownloadModel,
    PersistentBrowserSessionModel,
    StorageConnectionModel,
)
from skyvern.forge.sdk.schemas.browser_profiles import BrowserProfile
from skyvern.forge.sdk.schemas.persistent_browser_sessions import PersistentBrowserSession
from skyvern.schemas.storage_connections import (
    BrowserSessionDownloadResponse,
    CreateStorageConnectionRequest,
    DownloadStatus,
    StorageConnectionResponse,
    TestStorageConnectionResponse,
    UpdateStorageConnectionRequest,
)

LOG = structlog.get_logger()

ENCRYPTION_METHOD = "aes_gcm_v1"
SAFE_FILENAME_PATTERN = re.compile(r"[^A-Za-z0-9._() -]+")


class StorageConnectionService:
    """Manage per-organization S3-compatible connections and browser downloads."""

    async def create_connection(
        self,
        *,
        organization_id: str,
        request: CreateStorageConnectionRequest,
    ) -> StorageConnectionResponse:
        storage_connection_id = generate_storage_connection_id()
        encrypted_secret = self._encrypt_secret(
            request.secret_access_key,
            organization_id=organization_id,
            storage_connection_id=storage_connection_id,
        )

        try:
            async with app.DATABASE.Session() as session:
                if request.is_default:
                    await session.execute(
                        update(StorageConnectionModel)
                        .where(
                            StorageConnectionModel.organization_id == organization_id,
                            StorageConnectionModel.deleted_at.is_(None),
                        )
                        .values(is_default=False)
                    )

                connection = StorageConnectionModel(
                    storage_connection_id=storage_connection_id,
                    organization_id=organization_id,
                    name=request.name,
                    provider=request.provider.value,
                    bucket_name=request.bucket_name,
                    endpoint_url=request.endpoint_url,
                    region=request.region,
                    key_prefix=request.key_prefix,
                    access_key_id=request.access_key_id,
                    encrypted_secret_access_key=encrypted_secret,
                    encryption_method=ENCRYPTION_METHOD,
                    presigned_url_ttl_seconds=request.presigned_url_ttl_seconds,
                    is_default=request.is_default,
                )
                session.add(connection)
                await session.commit()
                await session.refresh(connection)
                return self._connection_response(connection)
        except IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A storage connection named '{request.name}' already exists.",
            ) from exc

    async def list_connections(self, *, organization_id: str) -> list[StorageConnectionResponse]:
        async with app.DATABASE.Session() as session:
            connections = (
                await session.scalars(
                    select(StorageConnectionModel)
                    .where(
                        StorageConnectionModel.organization_id == organization_id,
                        StorageConnectionModel.deleted_at.is_(None),
                    )
                    .order_by(StorageConnectionModel.created_at.asc())
                )
            ).all()
            return [self._connection_response(connection) for connection in connections]

    async def get_connection(
        self,
        *,
        organization_id: str,
        storage_connection_id: str,
    ) -> StorageConnectionResponse:
        connection = await self._get_connection_model(
            organization_id=organization_id,
            storage_connection_id=storage_connection_id,
        )
        return self._connection_response(connection)

    async def update_connection(
        self,
        *,
        organization_id: str,
        storage_connection_id: str,
        request: UpdateStorageConnectionRequest,
    ) -> StorageConnectionResponse:
        try:
            async with app.DATABASE.Session() as session:
                connection = (
                    await session.scalars(
                        select(StorageConnectionModel).where(
                            StorageConnectionModel.storage_connection_id == storage_connection_id,
                            StorageConnectionModel.organization_id == organization_id,
                            StorageConnectionModel.deleted_at.is_(None),
                        )
                    )
                ).first()
                if not connection:
                    self._raise_not_found(storage_connection_id)

                fields = request.model_fields_set
                for field in (
                    "name",
                    "provider",
                    "bucket_name",
                    "endpoint_url",
                    "region",
                    "key_prefix",
                    "access_key_id",
                    "presigned_url_ttl_seconds",
                ):
                    if field not in fields:
                        continue
                    value = getattr(request, field)
                    if field == "provider" and value is not None:
                        value = value.value
                    setattr(connection, field, value)

                if request.secret_access_key is not None:
                    connection.encrypted_secret_access_key = self._encrypt_secret(
                        request.secret_access_key,
                        organization_id=organization_id,
                        storage_connection_id=storage_connection_id,
                    )
                    connection.encryption_method = ENCRYPTION_METHOD

                if request.is_default is True:
                    await session.execute(
                        update(StorageConnectionModel)
                        .where(
                            StorageConnectionModel.organization_id == organization_id,
                            StorageConnectionModel.storage_connection_id != storage_connection_id,
                            StorageConnectionModel.deleted_at.is_(None),
                        )
                        .values(is_default=False)
                    )
                    connection.is_default = True
                elif request.is_default is False:
                    connection.is_default = False

                await session.commit()
                await session.refresh(connection)
                return self._connection_response(connection)
        except IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Another storage connection already uses that name.",
            ) from exc

    async def delete_connection(self, *, organization_id: str, storage_connection_id: str) -> None:
        async with app.DATABASE.Session() as session:
            connection = (
                await session.scalars(
                    select(StorageConnectionModel).where(
                        StorageConnectionModel.storage_connection_id == storage_connection_id,
                        StorageConnectionModel.organization_id == organization_id,
                        StorageConnectionModel.deleted_at.is_(None),
                    )
                )
            ).first()
            if not connection:
                self._raise_not_found(storage_connection_id)

            profile_count = await session.scalar(
                select(func.count())
                .select_from(BrowserProfileModel)
                .where(
                    BrowserProfileModel.organization_id == organization_id,
                    BrowserProfileModel.default_storage_connection_id == storage_connection_id,
                    BrowserProfileModel.deleted_at.is_(None),
                )
            )
            download_count = await session.scalar(
                select(func.count())
                .select_from(BrowserSessionDownloadModel)
                .where(
                    BrowserSessionDownloadModel.organization_id == organization_id,
                    BrowserSessionDownloadModel.storage_connection_id == storage_connection_id,
                )
            )
            active_session_count = await session.scalar(
                select(func.count())
                .select_from(PersistentBrowserSessionModel)
                .where(
                    PersistentBrowserSessionModel.organization_id == organization_id,
                    PersistentBrowserSessionModel.storage_connection_id == storage_connection_id,
                    PersistentBrowserSessionModel.completed_at.is_(None),
                    PersistentBrowserSessionModel.deleted_at.is_(None),
                )
            )
            if profile_count or download_count or active_session_count:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Storage connection is still referenced by a profile, active browser session, or download.",
                )

            connection.deleted_at = datetime.utcnow()
            connection.is_default = False
            connection.access_key_id = ""
            connection.encrypted_secret_access_key = ""
            await session.commit()

    async def test_connection(
        self,
        *,
        organization_id: str,
        storage_connection_id: str,
    ) -> TestStorageConnectionResponse:
        connection = await self._get_connection_model(
            organization_id=organization_id,
            storage_connection_id=storage_connection_id,
        )
        tested_at = datetime.utcnow()
        error: str | None = None
        result_status = "success"
        try:
            client = self._client_for_connection(connection)
            await client.head_bucket(connection.bucket_name)
        except Exception:
            result_status = "failed"
            error = "Unable to access the bucket with the configured endpoint and credentials."
            LOG.warning(
                "Storage connection test failed",
                organization_id=organization_id,
                storage_connection_id=storage_connection_id,
                provider=connection.provider,
                bucket_name=connection.bucket_name,
                endpoint_url=connection.endpoint_url,
                exc_info=True,
            )

        async with app.DATABASE.Session() as session:
            await session.execute(
                update(StorageConnectionModel)
                .where(
                    StorageConnectionModel.storage_connection_id == storage_connection_id,
                    StorageConnectionModel.organization_id == organization_id,
                )
                .values(last_tested_at=tested_at, last_test_error=error)
            )
            await session.commit()

        return TestStorageConnectionResponse(
            storage_connection_id=storage_connection_id,
            status=result_status,
            tested_at=tested_at,
            error=error,
        )

    async def resolve_connection_id(
        self,
        *,
        organization_id: str,
        requested_connection_id: str | None,
        browser_profile: BrowserProfile | None,
    ) -> str | None:
        candidate = requested_connection_id or (
            browser_profile.default_storage_connection_id if browser_profile else None
        )
        if candidate:
            await self._get_connection_model(
                organization_id=organization_id,
                storage_connection_id=candidate,
            )
            return candidate

        async with app.DATABASE.Session() as session:
            default_connection = (
                await session.scalars(
                    select(StorageConnectionModel)
                    .where(
                        StorageConnectionModel.organization_id == organization_id,
                        StorageConnectionModel.is_default.is_(True),
                        StorageConnectionModel.deleted_at.is_(None),
                    )
                    .order_by(StorageConnectionModel.modified_at.desc())
                )
            ).first()
            return default_connection.storage_connection_id if default_connection else None

    async def validate_profile_connection(
        self,
        *,
        organization_id: str,
        storage_connection_id: str | None,
    ) -> None:
        if storage_connection_id:
            await self._get_connection_model(
                organization_id=organization_id,
                storage_connection_id=storage_connection_id,
            )

    async def upload_browser_download(
        self,
        *,
        browser_session: PersistentBrowserSession,
        local_file_path: str,
        suggested_filename: str,
        filename_override: str | None = None,
    ) -> BrowserSessionDownloadResponse:
        storage_connection_id = browser_session.storage_connection_id
        if not storage_connection_id:
            raise ValueError(
                "No storage connection is configured for this session. "
                "Choose a bucket when opening the session or configure a default bucket."
            )

        if not os.path.isfile(local_file_path):
            raise ValueError("The completed browser download file was not found.")
        size_bytes = os.path.getsize(local_file_path)
        if size_bytes <= 0:
            raise ValueError("The completed browser download is empty and was not uploaded.")

        connection = await self._get_connection_model(
            organization_id=browser_session.organization_id,
            storage_connection_id=storage_connection_id,
        )
        filename = self._safe_filename(filename_override or suggested_filename)
        download_id = generate_browser_session_download_id()
        object_key = self._object_key(
            connection=connection,
            browser_session=browser_session,
            download_id=download_id,
            filename=filename,
        )
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        checksum = calculate_sha256_for_file(local_file_path)

        async with app.DATABASE.Session() as session:
            download = BrowserSessionDownloadModel(
                download_id=download_id,
                organization_id=browser_session.organization_id,
                browser_session_id=browser_session.persistent_browser_session_id,
                storage_connection_id=storage_connection_id,
                object_key=object_key,
                original_filename=filename,
                content_type=content_type,
                size_bytes=size_bytes,
                sha256=checksum,
                status=DownloadStatus.UPLOADING.value,
            )
            session.add(download)
            await session.commit()

        try:
            client = self._client_for_connection(connection)
            uri = f"s3://{connection.bucket_name}/{object_key}"
            await client.upload_file_from_path(
                uri=uri,
                file_path=local_file_path,
                metadata={
                    "sha256_checksum": checksum,
                    "original_filename": filename,
                    "browser_session_id": browser_session.persistent_browser_session_id,
                    "download_id": download_id,
                },
                raise_exception=True,
                content_type=content_type,
            )
            uploaded_object = await client.get_object_info(uri)
            uploaded_size = int(uploaded_object.get("ContentLength", -1))
            if uploaded_size != size_bytes:
                raise RuntimeError(
                    f"Uploaded object size mismatch: expected {size_bytes} bytes, got {uploaded_size} bytes."
                )
        except Exception as exc:
            LOG.exception(
                "Browser download upload failed",
                organization_id=browser_session.organization_id,
                browser_session_id=browser_session.persistent_browser_session_id,
                storage_connection_id=storage_connection_id,
                download_id=download_id,
            )
            async with app.DATABASE.Session() as session:
                await session.execute(
                    update(BrowserSessionDownloadModel)
                    .where(BrowserSessionDownloadModel.download_id == download_id)
                    .values(status=DownloadStatus.FAILED.value, error="Upload to storage failed.")
                )
                await session.commit()
            raise RuntimeError("Download completed in the browser but upload to storage failed.") from exc

        completed_at = datetime.utcnow()
        async with app.DATABASE.Session() as session:
            await session.execute(
                update(BrowserSessionDownloadModel)
                .where(BrowserSessionDownloadModel.download_id == download_id)
                .values(status=DownloadStatus.READY.value, completed_at=completed_at, error=None)
            )
            await session.commit()

        # Signing is intentionally outside the upload failure handler. If URL
        # generation fails, the object remains ready and can be re-signed later.
        return await self.get_download(
            organization_id=browser_session.organization_id,
            browser_session_id=browser_session.persistent_browser_session_id,
            download_id=download_id,
            include_signed_url=True,
        )

    async def list_downloads(
        self,
        *,
        organization_id: str,
        browser_session_id: str,
    ) -> list[BrowserSessionDownloadResponse]:
        await self._validate_browser_session_owner(
            organization_id=organization_id,
            browser_session_id=browser_session_id,
        )
        async with app.DATABASE.Session() as session:
            downloads = (
                await session.scalars(
                    select(BrowserSessionDownloadModel)
                    .where(
                        BrowserSessionDownloadModel.organization_id == organization_id,
                        BrowserSessionDownloadModel.browser_session_id == browser_session_id,
                    )
                    .order_by(BrowserSessionDownloadModel.created_at.desc())
                )
            ).all()
        return [self._download_response(download) for download in downloads]

    async def get_download(
        self,
        *,
        organization_id: str,
        browser_session_id: str,
        download_id: str,
        include_signed_url: bool,
    ) -> BrowserSessionDownloadResponse:
        await self._validate_browser_session_owner(
            organization_id=organization_id,
            browser_session_id=browser_session_id,
        )
        async with app.DATABASE.Session() as session:
            download = (
                await session.scalars(
                    select(BrowserSessionDownloadModel).where(
                        BrowserSessionDownloadModel.download_id == download_id,
                        BrowserSessionDownloadModel.organization_id == organization_id,
                        BrowserSessionDownloadModel.browser_session_id == browser_session_id,
                    )
                )
            ).first()
        if not download:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Download not found.")

        response = self._download_response(download)
        if not include_signed_url or download.status != DownloadStatus.READY.value or not download.object_key:
            return response

        connection = await self._get_connection_model(
            organization_id=organization_id,
            storage_connection_id=download.storage_connection_id,
        )
        client = self._client_for_connection(connection)
        urls = await client.create_presigned_urls(
            [f"s3://{connection.bucket_name}/{download.object_key}"],
            expires_in=connection.presigned_url_ttl_seconds,
        )
        if not urls:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unable to create a signed download URL.",
            )
        response.download_url = urls[0]
        response.expires_at = datetime.now(timezone.utc) + timedelta(seconds=connection.presigned_url_ttl_seconds)
        return response

    async def connection_summary(
        self,
        *,
        organization_id: str,
        storage_connection_id: str | None,
    ) -> tuple[str | None, str | None]:
        if not storage_connection_id:
            return None, None
        async with app.DATABASE.Session() as session:
            connection = (
                await session.scalars(
                    select(StorageConnectionModel).where(
                        StorageConnectionModel.storage_connection_id == storage_connection_id,
                        StorageConnectionModel.organization_id == organization_id,
                    )
                )
            ).first()
        return storage_connection_id, connection.name if connection else None

    async def _get_connection_model(
        self,
        *,
        organization_id: str,
        storage_connection_id: str,
    ) -> StorageConnectionModel:
        async with app.DATABASE.Session() as session:
            connection = (
                await session.scalars(
                    select(StorageConnectionModel).where(
                        StorageConnectionModel.storage_connection_id == storage_connection_id,
                        StorageConnectionModel.organization_id == organization_id,
                        StorageConnectionModel.deleted_at.is_(None),
                    )
                )
            ).first()
            if not connection:
                self._raise_not_found(storage_connection_id)
            return connection

    async def _validate_browser_session_owner(self, *, organization_id: str, browser_session_id: str) -> None:
        async with app.DATABASE.Session() as session:
            exists = await session.scalar(
                select(func.count())
                .select_from(PersistentBrowserSessionModel)
                .where(
                    PersistentBrowserSessionModel.persistent_browser_session_id == browser_session_id,
                    PersistentBrowserSessionModel.organization_id == organization_id,
                    PersistentBrowserSessionModel.deleted_at.is_(None),
                )
            )
        if not exists:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Browser session not found.")

    def _client_for_connection(self, connection: StorageConnectionModel) -> AsyncAWSClient:
        secret = self._decrypt_secret(
            connection.encrypted_secret_access_key,
            organization_id=connection.organization_id,
            storage_connection_id=connection.storage_connection_id,
            encryption_method=connection.encryption_method,
        )
        return AsyncAWSClient(
            aws_access_key_id=connection.access_key_id,
            aws_secret_access_key=secret,
            region_name=connection.region,
            endpoint_url=connection.endpoint_url,
        )

    def _encrypt_secret(self, secret: str, *, organization_id: str, storage_connection_id: str) -> str:
        nonce = os.urandom(12)
        ciphertext = AESGCM(self._encryption_key()).encrypt(
            nonce,
            secret.encode("utf-8"),
            self._associated_data(organization_id, storage_connection_id),
        )
        return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")

    def _decrypt_secret(
        self,
        encrypted_secret: str,
        *,
        organization_id: str,
        storage_connection_id: str,
        encryption_method: str,
    ) -> str:
        if encryption_method != ENCRYPTION_METHOD:
            raise RuntimeError("Unsupported storage credential encryption method.")
        payload = base64.urlsafe_b64decode(encrypted_secret.encode("ascii"))
        plaintext = AESGCM(self._encryption_key()).decrypt(
            payload[:12],
            payload[12:],
            self._associated_data(organization_id, storage_connection_id),
        )
        return plaintext.decode("utf-8")

    @staticmethod
    def _associated_data(organization_id: str, storage_connection_id: str) -> bytes:
        return f"{organization_id}:{storage_connection_id}".encode()

    @staticmethod
    def _encryption_key() -> bytes:
        return hashlib.sha256(settings.ENCRYPTOR_AES_SECRET_KEY.encode("utf-8")).digest()

    @staticmethod
    def _connection_response(connection: StorageConnectionModel) -> StorageConnectionResponse:
        access_key = connection.access_key_id
        hint = f"{access_key[:4]}…{access_key[-4:]}" if len(access_key) > 8 else "••••"
        return StorageConnectionResponse(
            storage_connection_id=connection.storage_connection_id,
            organization_id=connection.organization_id,
            name=connection.name,
            provider=connection.provider,
            bucket_name=connection.bucket_name,
            endpoint_url=connection.endpoint_url,
            region=connection.region,
            key_prefix=connection.key_prefix,
            access_key_id_hint=hint,
            has_secret_access_key=bool(connection.encrypted_secret_access_key),
            presigned_url_ttl_seconds=connection.presigned_url_ttl_seconds,
            is_default=connection.is_default,
            last_tested_at=connection.last_tested_at,
            last_test_error=connection.last_test_error,
            created_at=connection.created_at,
            modified_at=connection.modified_at,
            deleted_at=connection.deleted_at,
        )

    @staticmethod
    def _download_response(download: BrowserSessionDownloadModel) -> BrowserSessionDownloadResponse:
        return BrowserSessionDownloadResponse(
            download_id=download.download_id,
            browser_session_id=download.browser_session_id,
            storage_connection_id=download.storage_connection_id,
            filename=download.original_filename,
            content_type=download.content_type,
            size_bytes=download.size_bytes,
            sha256=download.sha256,
            status=download.status,
            error=download.error,
            created_at=download.created_at,
            completed_at=download.completed_at,
        )

    @staticmethod
    def _object_key(
        *,
        connection: StorageConnectionModel,
        browser_session: PersistentBrowserSession,
        download_id: str,
        filename: str,
    ) -> str:
        parts = [
            connection.key_prefix,
            "playwright",
            browser_session.organization_id,
            browser_session.persistent_browser_session_id,
            download_id,
            filename,
        ]
        return "/".join(part.strip("/") for part in parts if part)

    @staticmethod
    def _safe_filename(filename: str) -> str:
        candidate = Path(filename).name.strip().replace("\x00", "")
        candidate = SAFE_FILENAME_PATTERN.sub("_", candidate)
        candidate = candidate[:255].strip(" .")
        return candidate or "download"

    @staticmethod
    def _raise_not_found(storage_connection_id: str) -> None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Storage connection {storage_connection_id} not found.",
        )


storage_connection_service = StorageConnectionService()
