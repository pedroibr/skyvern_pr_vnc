from __future__ import annotations

from fastapi import Depends, Path, Query

from skyvern.exceptions import BrowserProfileNotFound
from skyvern.forge import app
from skyvern.forge.sdk.routes.routers import base_router
from skyvern.forge.sdk.schemas.organizations import Organization
from skyvern.forge.sdk.services import org_auth_service
from skyvern.schemas.playwright_sessions import (
    CreatePlaywrightSessionRequest,
    PlaywrightActionRequest,
    PlaywrightActionResponse,
    PlaywrightSessionResponse,
    PublicPlaywrightSessionResponse,
)
from skyvern.schemas.storage_connections import BrowserSessionDownloadResponse
from skyvern.services.playwright_session_service import playwright_session_service
from skyvern.services.storage_connection_service import storage_connection_service


@base_router.post(
    "/playwright/sessions",
    response_model=PlaywrightSessionResponse,
    tags=["Playwright"],
    summary="Create Playwright session",
    description="Create a browser session that can be controlled through Playwright-style REST actions.",
)
@base_router.post(
    "/playwright/sessions/",
    response_model=PlaywrightSessionResponse,
    include_in_schema=False,
)
async def create_playwright_session(
    request: CreatePlaywrightSessionRequest = CreatePlaywrightSessionRequest(),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> PlaywrightSessionResponse:
    return await playwright_session_service.create_session(
        organization_id=current_org.organization_id,
        request=request,
    )


@base_router.post(
    "/browser_profiles/{profile_id}/playwright_sessions",
    response_model=PlaywrightSessionResponse,
    tags=["Playwright"],
    summary="Create Playwright session from profile",
    description="Create a Playwright-controllable browser session from an existing browser profile.",
)
@base_router.post(
    "/browser_profiles/{profile_id}/playwright_sessions/",
    response_model=PlaywrightSessionResponse,
    include_in_schema=False,
)
async def create_playwright_session_from_profile(
    request: CreatePlaywrightSessionRequest = CreatePlaywrightSessionRequest(),
    profile_id: str = Path(..., description="Browser profile ID. browser_profile_id starts with bp_."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> PlaywrightSessionResponse:
    profile = await app.DATABASE.get_browser_profile(profile_id=profile_id, organization_id=current_org.organization_id)
    if not profile:
        raise BrowserProfileNotFound(profile_id=profile_id, organization_id=current_org.organization_id)

    request = request.model_copy(
        update={
            "browser_profile_id": profile_id,
            "proxy_url": request.proxy_url or profile.proxy_url,
        }
    )
    return await playwright_session_service.create_session(
        organization_id=current_org.organization_id,
        request=request,
    )


@base_router.get(
    "/playwright/sessions/{playwright_session_id}",
    response_model=PlaywrightSessionResponse,
    tags=["Playwright"],
    summary="Get Playwright session",
)
@base_router.get(
    "/playwright/sessions/{playwright_session_id}/",
    response_model=PlaywrightSessionResponse,
    include_in_schema=False,
)
async def get_playwright_session(
    playwright_session_id: str = Path(..., description="Playwright session ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> PlaywrightSessionResponse:
    return await playwright_session_service.get_session(
        organization_id=current_org.organization_id,
        playwright_session_id=playwright_session_id,
    )


@base_router.get(
    "/public/browser_sessions/{browser_session_id}",
    response_model=PublicPlaywrightSessionResponse,
    tags=["Playwright"],
    summary="Get public browser session viewer metadata",
    description="Validate a public read-only browser session token and return minimal viewer metadata.",
)
async def get_public_browser_session(
    browser_session_id: str = Path(..., description="Browser session ID."),
    token: str = Query(..., description="Public read-only browser session token."),
) -> PublicPlaywrightSessionResponse:
    return await playwright_session_service.get_public_session(
        browser_session_id=browser_session_id,
        token=token,
    )


@base_router.post(
    "/playwright/sessions/{playwright_session_id}/actions",
    response_model=PlaywrightActionResponse,
    tags=["Playwright"],
    summary="Run Playwright action",
)
@base_router.post(
    "/playwright/sessions/{playwright_session_id}/actions/",
    response_model=PlaywrightActionResponse,
    include_in_schema=False,
)
async def run_playwright_action(
    request: PlaywrightActionRequest,
    playwright_session_id: str = Path(..., description="Playwright session ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> PlaywrightActionResponse:
    return await playwright_session_service.run_action(
        organization_id=current_org.organization_id,
        playwright_session_id=playwright_session_id,
        request=request,
    )


@base_router.get(
    "/playwright/sessions/{playwright_session_id}/snapshot",
    response_model=PlaywrightActionResponse,
    tags=["Playwright"],
    summary="Get Playwright session snapshot",
)
async def get_playwright_snapshot(
    playwright_session_id: str = Path(..., description="Playwright session ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> PlaywrightActionResponse:
    return await playwright_session_service.get_snapshot(
        organization_id=current_org.organization_id,
        playwright_session_id=playwright_session_id,
    )


@base_router.get(
    "/playwright/sessions/{playwright_session_id}/screenshot",
    response_model=PlaywrightActionResponse,
    tags=["Playwright"],
    summary="Get Playwright session screenshot",
)
async def get_playwright_screenshot(
    playwright_session_id: str = Path(..., description="Playwright session ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> PlaywrightActionResponse:
    return await playwright_session_service.get_screenshot(
        organization_id=current_org.organization_id,
        playwright_session_id=playwright_session_id,
    )


@base_router.get(
    "/playwright/sessions/{playwright_session_id}/downloads",
    response_model=list[BrowserSessionDownloadResponse],
    tags=["Playwright"],
    summary="List downloads from a Playwright session",
)
async def list_playwright_downloads(
    playwright_session_id: str = Path(..., description="Playwright session ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> list[BrowserSessionDownloadResponse]:
    return await storage_connection_service.list_downloads(
        organization_id=current_org.organization_id,
        browser_session_id=playwright_session_id,
    )


@base_router.post(
    "/playwright/sessions/{playwright_session_id}/downloads/{download_id}/signed-url",
    response_model=BrowserSessionDownloadResponse,
    tags=["Playwright"],
    summary="Create a fresh signed URL for a Playwright download",
)
async def create_playwright_download_signed_url(
    playwright_session_id: str = Path(..., description="Playwright session ID."),
    download_id: str = Path(..., description="Download ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> BrowserSessionDownloadResponse:
    return await storage_connection_service.get_download(
        organization_id=current_org.organization_id,
        browser_session_id=playwright_session_id,
        download_id=download_id,
        include_signed_url=True,
    )


@base_router.post(
    "/playwright/sessions/{playwright_session_id}/close",
    tags=["Playwright"],
    summary="Close Playwright session",
)
@base_router.post(
    "/playwright/sessions/{playwright_session_id}/close/",
    include_in_schema=False,
)
async def close_playwright_session(
    playwright_session_id: str = Path(..., description="Playwright session ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> dict[str, str]:
    return await playwright_session_service.close_session(
        organization_id=current_org.organization_id,
        playwright_session_id=playwright_session_id,
    )
