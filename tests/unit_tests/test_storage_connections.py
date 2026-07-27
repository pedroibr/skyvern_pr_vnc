from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Self
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.exceptions import InvalidTag
from pydantic import ValidationError

from skyvern.forge.request_logging import _sanitize_json_body
from skyvern.schemas.playwright_sessions import PlaywrightActionRequest
from skyvern.schemas.storage_connections import (
    BrowserSessionDownloadResponse,
    CreateStorageConnectionRequest,
    DownloadStatus,
)
from skyvern.services.playwright_session_service import PlaywrightSessionService
from skyvern.services.storage_connection_service import StorageConnectionService


class _DownloadContext:
    def __init__(self, download: MagicMock) -> None:
        self.value: asyncio.Future[MagicMock] = asyncio.Future()
        self.value.set_result(download)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        return None


def test_storage_secret_encryption_round_trip_and_tamper_detection() -> None:
    service = StorageConnectionService()
    encrypted = service._encrypt_secret(
        "super-secret",
        organization_id="o_test",
        storage_connection_id="stg_test",
    )

    assert encrypted != "super-secret"
    assert (
        service._decrypt_secret(
            encrypted,
            organization_id="o_test",
            storage_connection_id="stg_test",
            encryption_method="aes_gcm_v1",
        )
        == "super-secret"
    )

    with pytest.raises(InvalidTag):
        service._decrypt_secret(
            encrypted,
            organization_id="o_other",
            storage_connection_id="stg_test",
            encryption_method="aes_gcm_v1",
        )


def test_storage_connection_endpoint_rejects_embedded_credentials() -> None:
    with pytest.raises(ValidationError):
        CreateStorageConnectionRequest(
            name="R2",
            bucket_name="downloads",
            endpoint_url="https://user:password@example.com",
            access_key_id="access",
            secret_access_key="secret",
        )


def test_download_action_is_part_of_the_public_action_schema() -> None:
    request = PlaywrightActionRequest(action="download", selector="#export")
    assert request.action == "download"
    assert request.selector == "#export"


def test_storage_secret_is_redacted_from_request_logs() -> None:
    sanitized = _sanitize_json_body(
        '{"name":"R2","secret_access_key":"do-not-log","nested":{"secret_access_key":"also-secret"}}'
    )

    assert sanitized is not None
    assert "do-not-log" not in sanitized
    assert "also-secret" not in sanitized
    assert sanitized.count("****") == 2


@pytest.mark.asyncio
async def test_requested_storage_connection_overrides_profile_default() -> None:
    service = StorageConnectionService()
    profile = MagicMock()
    profile.default_storage_connection_id = "stg_profile"
    service._get_connection_model = AsyncMock(return_value=MagicMock())  # type: ignore[method-assign]

    resolved = await service.resolve_connection_id(
        organization_id="o_test",
        requested_connection_id="stg_request",
        browser_profile=profile,
    )

    assert resolved == "stg_request"
    service._get_connection_model.assert_awaited_once_with(  # type: ignore[attr-defined]
        organization_id="o_test",
        storage_connection_id="stg_request",
    )


@pytest.mark.asyncio
async def test_download_action_waits_for_download_and_returns_signed_url() -> None:
    page = MagicMock()
    locator = MagicMock()
    locator.click = AsyncMock()
    page.locator.return_value = locator

    download = MagicMock()
    download.suggested_filename = "report.zip"
    download.failure = AsyncMock(return_value=None)
    download.save_as = AsyncMock()
    page.expect_download.return_value = _DownloadContext(download)

    browser_session = MagicMock()
    browser_session.organization_id = "o_test"
    browser_session.persistent_browser_session_id = "pbs_test"
    browser_session.storage_connection_id = "stg_test"

    result_model = BrowserSessionDownloadResponse(
        download_id="dl_test",
        browser_session_id="pbs_test",
        storage_connection_id="stg_test",
        filename="report.zip",
        content_type="application/zip",
        size_bytes=100,
        sha256="abc",
        status=DownloadStatus.READY,
        download_url="https://example.com/signed",
        expires_at=datetime.now(UTC),
        created_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )

    with patch(
        "skyvern.services.playwright_session_service.storage_connection_service.upload_browser_download",
        new=AsyncMock(return_value=result_model),
    ) as upload:
        result = await PlaywrightSessionService()._execute_download(
            page,
            PlaywrightActionRequest(action="download", selector="#export"),
            browser_session,
        )

    locator.click.assert_awaited_once()
    download.save_as.assert_awaited_once()
    upload.assert_awaited_once()
    assert result["download_url"] == "https://example.com/signed"
    assert result["filename"] == "report.zip"
