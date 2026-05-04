from __future__ import annotations

import asyncio
import base64
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import structlog
from fastapi import HTTPException
from jose import JWTError, jwt
from playwright.async_api import Page

from skyvern.config import settings
from skyvern.forge import app
from skyvern.forge.sdk.core import skyvern_context
from skyvern.forge.sdk.core.skyvern_context import SkyvernContext
from skyvern.forge.sdk.schemas.persistent_browser_sessions import PersistentBrowserSession
from skyvern.schemas.playwright_sessions import (
    CreatePlaywrightSessionRequest,
    PlaywrightActionRequest,
    PlaywrightActionResponse,
    PlaywrightSessionResponse,
    PublicPlaywrightSessionResponse,
)
from skyvern.webeye.browser_state import BrowserState

LOG = structlog.get_logger()

PUBLIC_BROWSER_SESSION_VIEW_SCOPE = "browser_session_view"
PLAYWRIGHT_SESSION_RUNNABLE_TYPE = "playwright_session"
EXPIRED_SESSION_CLEANUP_INTERVAL_SECONDS = 60


class PlaywrightSessionService:
    def __init__(self) -> None:
        self._expired_session_cleanup_task: asyncio.Task[None] | None = None

    def start_expired_session_cleanup(self) -> None:
        if self._expired_session_cleanup_task and not self._expired_session_cleanup_task.done():
            return

        self._expired_session_cleanup_task = asyncio.create_task(self._expired_session_cleanup_loop())

    async def stop_expired_session_cleanup(self) -> None:
        if not self._expired_session_cleanup_task:
            return

        self._expired_session_cleanup_task.cancel()
        try:
            await self._expired_session_cleanup_task
        except asyncio.CancelledError:
            pass
        finally:
            self._expired_session_cleanup_task = None

    async def cleanup_expired_sessions(self) -> int:
        browser_sessions = await app.DATABASE.get_active_playwright_persistent_browser_sessions()
        now = datetime.utcnow()
        closed_count = 0

        for browser_session in browser_sessions:
            if not self._is_session_expired(browser_session, now):
                continue

            try:
                await app.PERSISTENT_SESSIONS_MANAGER.close_session(
                    browser_session.organization_id,
                    browser_session.persistent_browser_session_id,
                )
                closed_count += 1
                LOG.info(
                    "Closed expired Playwright session",
                    organization_id=browser_session.organization_id,
                    playwright_session_id=browser_session.persistent_browser_session_id,
                    timeout_minutes=browser_session.timeout_minutes,
                )
            except Exception:
                LOG.exception(
                    "Failed to close expired Playwright session",
                    organization_id=browser_session.organization_id,
                    playwright_session_id=browser_session.persistent_browser_session_id,
                )

        return closed_count

    async def create_session(
        self,
        *,
        organization_id: str,
        request: CreatePlaywrightSessionRequest,
    ) -> PlaywrightSessionResponse:
        proxy_url = request.proxy_url
        if request.browser_profile_id and not proxy_url:
            profile = await app.DATABASE.get_browser_profile(
                profile_id=request.browser_profile_id,
                organization_id=organization_id,
            )
            if not profile:
                raise HTTPException(status_code=404, detail=f"Browser profile {request.browser_profile_id} not found")
            proxy_url = profile.proxy_url

        browser_session = await app.PERSISTENT_SESSIONS_MANAGER.create_session(
            organization_id=organization_id,
            browser_profile_id=request.browser_profile_id,
            runnable_type=PLAYWRIGHT_SESSION_RUNNABLE_TYPE,
            timeout_minutes=request.timeout,
            proxy_location=request.proxy_location,
            proxy_url=proxy_url,
            extensions=request.extensions,
        )
        try:
            browser_state = await self._ensure_browser_state(
                organization_id=organization_id,
                browser_session=browser_session,
                initial_url=request.url,
            )
        except Exception:
            LOG.exception(
                "Failed to initialize Playwright session",
                organization_id=organization_id,
                playwright_session_id=browser_session.persistent_browser_session_id,
            )
            await app.PERSISTENT_SESSIONS_MANAGER.close_session(
                organization_id,
                browser_session.persistent_browser_session_id,
            )
            raise
        page = await browser_state.get_working_page()
        browser_session = await app.PERSISTENT_SESSIONS_MANAGER.get_session(
            browser_session.persistent_browser_session_id,
            organization_id,
        )
        if browser_session is None:
            raise HTTPException(status_code=404, detail="Browser session disappeared during creation")
        return await self._build_session_response(browser_session, page)

    async def get_session(self, *, organization_id: str, playwright_session_id: str) -> PlaywrightSessionResponse:
        browser_session = await self._get_browser_session_or_404(organization_id, playwright_session_id)
        browser_state = await app.PERSISTENT_SESSIONS_MANAGER.get_browser_state(
            browser_session.persistent_browser_session_id,
            organization_id=organization_id,
        )
        page = await browser_state.get_working_page() if browser_state else None
        return await self._build_session_response(browser_session, page)

    async def get_public_session(
        self,
        *,
        browser_session_id: str,
        token: str,
    ) -> PublicPlaywrightSessionResponse:
        organization_id = await self.authorize_public_view(
            browser_session_id=browser_session_id,
            token=token,
        )
        browser_session = await app.DATABASE.get_persistent_browser_session(browser_session_id, organization_id)
        if not browser_session:
            raise HTTPException(status_code=404, detail=f"Browser session {browser_session_id} not found")

        browser_state = await app.PERSISTENT_SESSIONS_MANAGER.get_browser_state(
            browser_session.persistent_browser_session_id,
            organization_id=organization_id,
        )
        page = await browser_state.get_working_page() if browser_state else None
        current_url, title = await self._page_identity(page)
        return PublicPlaywrightSessionResponse(
            browser_session_id=browser_session.persistent_browser_session_id,
            current_url=current_url,
            title=title,
            completed_at=browser_session.completed_at,
            created_at=browser_session.created_at,
            modified_at=browser_session.modified_at,
        )

    async def authorize_public_view(self, *, browser_session_id: str, token: str) -> str:
        try:
            payload = jwt.decode(
                token,
                settings.SECRET_KEY,
                algorithms=[settings.SIGNATURE_ALGORITHM],
            )
        except JWTError:
            LOG.warning("Invalid public browser session token", browser_session_id=browser_session_id, exc_info=True)
            raise HTTPException(status_code=403, detail="Invalid public browser session token")

        if payload.get("scope") != PUBLIC_BROWSER_SESSION_VIEW_SCOPE:
            raise HTTPException(status_code=403, detail="Invalid public browser session token scope")
        if payload.get("sub") != browser_session_id:
            raise HTTPException(status_code=403, detail="Public browser session token does not match session")

        organization_id = payload.get("organization_id")
        if not organization_id:
            raise HTTPException(status_code=403, detail="Invalid public browser session token")

        browser_session = await app.DATABASE.get_persistent_browser_session(browser_session_id, organization_id)
        if not browser_session:
            raise HTTPException(status_code=404, detail=f"Browser session {browser_session_id} not found")
        if browser_session.completed_at:
            raise HTTPException(status_code=410, detail=f"Browser session {browser_session_id} is closed")

        return organization_id

    async def close_session(self, *, organization_id: str, playwright_session_id: str) -> dict[str, str]:
        browser_session = await self._get_browser_session_or_404(organization_id, playwright_session_id)
        await app.PERSISTENT_SESSIONS_MANAGER.close_session(
            organization_id,
            browser_session.persistent_browser_session_id,
        )
        return {"message": "Playwright session closed", "playwright_session_id": playwright_session_id}

    async def run_action(
        self,
        *,
        organization_id: str,
        playwright_session_id: str,
        request: PlaywrightActionRequest,
    ) -> PlaywrightActionResponse:
        browser_session = await self._get_browser_session_or_404(organization_id, playwright_session_id)
        browser_state = await self._ensure_browser_state(
            organization_id=organization_id,
            browser_session=browser_session,
        )
        page = await browser_state.must_get_working_page()
        try:
            async with asyncio.timeout(request.timeout_ms / 1000):
                result = await self._execute_action(page, request)
            current_url, title = await self._page_identity(page)
            screenshot_base64 = result if request.action == "screenshot" else None
            snapshot = result if request.action == "snapshot" else None
            action_result = None if request.action in {"screenshot", "snapshot"} else result
            return PlaywrightActionResponse(
                action=request.action,
                status="success",
                current_url=current_url,
                title=title,
                result=action_result,
                screenshot_base64=screenshot_base64,
                snapshot=snapshot,
            )
        except Exception as exc:
            LOG.warning(
                "Playwright action failed",
                organization_id=organization_id,
                playwright_session_id=playwright_session_id,
                action=request.action,
                exc_info=True,
            )
            current_url, title = await self._page_identity(page)
            return PlaywrightActionResponse(
                action=request.action,
                status="failed",
                current_url=current_url,
                title=title,
                error=str(exc),
            )

    async def get_snapshot(self, *, organization_id: str, playwright_session_id: str) -> PlaywrightActionResponse:
        return await self.run_action(
            organization_id=organization_id,
            playwright_session_id=playwright_session_id,
            request=PlaywrightActionRequest(action="snapshot"),
        )

    async def get_screenshot(self, *, organization_id: str, playwright_session_id: str) -> PlaywrightActionResponse:
        return await self.run_action(
            organization_id=organization_id,
            playwright_session_id=playwright_session_id,
            request=PlaywrightActionRequest(action="screenshot"),
        )

    async def _ensure_browser_state(
        self,
        *,
        organization_id: str,
        browser_session: PersistentBrowserSession,
        initial_url: str | None = None,
    ) -> BrowserState:
        existing_state = await app.PERSISTENT_SESSIONS_MANAGER.get_browser_state(
            browser_session.persistent_browser_session_id,
            organization_id=organization_id,
        )
        if existing_state:
            page = await existing_state.get_or_create_page(url=initial_url)
            if initial_url and page.url.rstrip("/") != initial_url.rstrip("/"):
                await existing_state.navigate_to_url(page=page, url=initial_url)
            return existing_state

        display: str | None = None
        cdp_port: int | None = None
        browser_address: str | None = None
        ip_address: str | None = None
        if settings.ENV == "local":
            resources = await app.PERSISTENT_SESSIONS_MANAGER.get_or_allocate_local_browser_resources(
                browser_session.persistent_browser_session_id,
                organization_id,
            )
            display = resources.display
            cdp_port = resources.cdp_port
            browser_address = resources.browser_address
            ip_address = resources.ip_address

        ctx = SkyvernContext(
            request_id=str(uuid.uuid4()),
            organization_id=organization_id,
            browser_session_id=browser_session.persistent_browser_session_id,
        )
        skyvern_context.set(ctx)
        try:
            browser_state = await app.BROWSER_MANAGER._create_browser_state(
                url=initial_url or "about:blank",
                organization_id=organization_id,
                browser_profile_id=browser_session.browser_profile_id,
                proxy_location=browser_session.proxy_location,
                proxy_url=browser_session.proxy_url,
                display=display,
                cdp_port=cdp_port,
            )
            await browser_state.get_or_create_page(
                url=initial_url or "about:blank",
                organization_id=organization_id,
                browser_profile_id=browser_session.browser_profile_id,
                proxy_location=browser_session.proxy_location,
                proxy_url=browser_session.proxy_url,
            )
            await app.PERSISTENT_SESSIONS_MANAGER.set_browser_state(
                browser_session.persistent_browser_session_id,
                browser_state,
            )
            if browser_address and ip_address:
                await app.DATABASE.set_persistent_browser_session_browser_address(
                    browser_session_id=browser_session.persistent_browser_session_id,
                    browser_address=browser_address,
                    ip_address=ip_address,
                    ecs_task_arn=None,
                    organization_id=organization_id,
                )
            return browser_state
        finally:
            skyvern_context.reset()

    async def _execute_action(self, page: Page, request: PlaywrightActionRequest) -> Any:
        if request.action == "goto":
            if not request.url:
                raise ValueError("goto requires url")
            response = await page.goto(request.url, timeout=request.timeout_ms)
            await page.wait_for_load_state("domcontentloaded", timeout=request.timeout_ms)
            return {"status": response.status if response else None, "url": page.url}

        if request.action == "click":
            if request.selector:
                await page.locator(request.selector).click(
                    button=request.button,
                    click_count=request.click_count,
                    timeout=request.timeout_ms,
                )
                return None
            if request.x is None or request.y is None:
                raise ValueError("click requires selector or x/y")
            await page.mouse.click(request.x, request.y, button=request.button, click_count=request.click_count)
            return None

        if request.action == "fill":
            if not request.selector or request.text is None:
                raise ValueError("fill requires selector and text")
            await page.locator(request.selector).fill(request.text, timeout=request.timeout_ms)
            return None

        if request.action == "press":
            if not request.key:
                raise ValueError("press requires key")
            if request.selector:
                await page.locator(request.selector).press(request.key, timeout=request.timeout_ms)
            else:
                await page.keyboard.press(request.key)
            return None

        if request.action == "type":
            if request.text is None:
                raise ValueError("type requires text")
            if request.selector:
                await page.locator(request.selector).type(request.text, timeout=request.timeout_ms)
            else:
                await page.keyboard.type(request.text)
            return None

        if request.action == "scroll":
            if request.selector:
                await page.locator(request.selector).evaluate(
                    "(element, delta) => element.scrollBy(delta.delta_x, delta.delta_y)",
                    {"delta_x": request.delta_x, "delta_y": request.delta_y},
                )
            else:
                await page.mouse.wheel(request.delta_x, request.delta_y)
            return None

        if request.action == "mouse_move":
            if request.x is None or request.y is None:
                raise ValueError("mouse_move requires x/y")
            await page.mouse.move(request.x, request.y)
            return None

        if request.action == "mouse_click":
            if request.x is None or request.y is None:
                raise ValueError("mouse_click requires x/y")
            await page.mouse.click(request.x, request.y, button=request.button, click_count=request.click_count)
            return None

        if request.action == "wait_for_selector":
            if not request.selector:
                raise ValueError("wait_for_selector requires selector")
            await page.wait_for_selector(request.selector, timeout=request.timeout_ms)
            return None

        if request.action == "wait":
            await asyncio.sleep(request.wait_seconds)
            return None

        if request.action == "evaluate":
            if not request.expression:
                raise ValueError("evaluate requires expression")
            return await page.evaluate(request.expression, request.arg)

        if request.action == "screenshot":
            screenshot = await page.screenshot(full_page=request.full_page, type="png", timeout=request.timeout_ms)
            return base64.b64encode(screenshot).decode("ascii")

        if request.action == "snapshot":
            return await self._snapshot(page)

        raise ValueError(f"Unsupported action {request.action}")

    async def _snapshot(self, page: Page) -> dict[str, Any]:
        data = await page.evaluate(
            """() => {
                const visible = (el) => {
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    return (
                        style.visibility !== 'hidden'
                        && style.display !== 'none'
                        && rect.width > 0
                        && rect.height > 0
                    );
                };
                const selectorFor = (el) => {
                    if (el.id) return `#${CSS.escape(el.id)}`;
                    const attr = (
                        el.getAttribute('name')
                        || el.getAttribute('aria-label')
                        || el.getAttribute('placeholder')
                    );
                    if (!attr) return el.tagName.toLowerCase();
                    const attrName = (
                        el.getAttribute('name')
                        ? 'name'
                        : el.getAttribute('aria-label')
                            ? 'aria-label'
                            : 'placeholder'
                    );
                    return `${el.tagName.toLowerCase()}[${attrName}="${attr.replace(/"/g, '\\"')}"]`;
                };
                const interactiveSelector = [
                    'a',
                    'button',
                    'input',
                    'textarea',
                    'select',
                    '[role="button"]',
                    '[contenteditable="true"]',
                ].join(',');
                const elements = Array.from(document.querySelectorAll(interactiveSelector))
                    .filter(visible)
                    .slice(0, 75)
                    .map((el) => {
                        const rect = el.getBoundingClientRect();
                        const text = (
                            el.innerText
                            || el.value
                            || el.getAttribute('aria-label')
                            || el.getAttribute('placeholder')
                            || ''
                        );
                        return {
                            tag: el.tagName.toLowerCase(),
                            selector: selectorFor(el),
                            text: text.slice(0, 200),
                            x: Math.round(rect.x),
                            y: Math.round(rect.y),
                            width: Math.round(rect.width),
                            height: Math.round(rect.height),
                        };
                    });
                return {
                    url: window.location.href,
                    title: document.title,
                    text: (document.body?.innerText || '').slice(0, 12000),
                    elements,
                };
            }"""
        )
        return data

    async def _get_browser_session_or_404(
        self,
        organization_id: str,
        playwright_session_id: str,
    ) -> PersistentBrowserSession:
        browser_session = await app.PERSISTENT_SESSIONS_MANAGER.get_session(
            playwright_session_id,
            organization_id,
        )
        if not browser_session:
            raise HTTPException(status_code=404, detail=f"Playwright session {playwright_session_id} not found")
        if browser_session.completed_at:
            raise HTTPException(status_code=410, detail=f"Playwright session {playwright_session_id} is closed")
        return browser_session

    async def _build_session_response(
        self,
        browser_session: PersistentBrowserSession,
        page: Page | None,
    ) -> PlaywrightSessionResponse:
        current_url, title = await self._page_identity(page)
        app_url = (
            f"{settings.SKYVERN_APP_URL.rstrip('/')}"
            f"/browser-session/{browser_session.persistent_browser_session_id}"
        )
        return PlaywrightSessionResponse(
            playwright_session_id=browser_session.persistent_browser_session_id,
            browser_session_id=browser_session.persistent_browser_session_id,
            organization_id=browser_session.organization_id,
            browser_profile_id=browser_session.browser_profile_id,
            browser_address=browser_session.browser_address,
            app_url=app_url,
            public_app_url=self._build_public_app_url(browser_session),
            current_url=current_url,
            title=title,
            started_at=browser_session.started_at,
            completed_at=browser_session.completed_at,
            created_at=browser_session.created_at,
            modified_at=browser_session.modified_at,
        )

    def _build_public_app_url(self, browser_session: PersistentBrowserSession) -> str:
        token = self._create_public_view_token(browser_session)
        encoded_token = quote(token, safe="")
        return (
            f"{settings.SKYVERN_APP_URL.rstrip('/')}"
            f"/public/browser-session/{browser_session.persistent_browser_session_id}"
            f"?token={encoded_token}"
        )

    def _create_public_view_token(self, browser_session: PersistentBrowserSession) -> str:
        timeout_minutes = browser_session.timeout_minutes or 60
        starts_at = self._to_utc_naive(browser_session.started_at or datetime.utcnow())
        expires_at = starts_at + timedelta(minutes=timeout_minutes)
        now = datetime.utcnow()
        if expires_at <= now:
            expires_at = now + timedelta(minutes=5)

        payload = {
            "sub": browser_session.persistent_browser_session_id,
            "organization_id": browser_session.organization_id,
            "scope": PUBLIC_BROWSER_SESSION_VIEW_SCOPE,
            "exp": expires_at,
        }
        return jwt.encode(
            payload,
            settings.SECRET_KEY,
            algorithm=settings.SIGNATURE_ALGORITHM,
        )

    async def _page_identity(self, page: Page | None) -> tuple[str | None, str | None]:
        if not page or page.is_closed():
            return None, None
        title: str | None = None
        try:
            title = await page.title()
        except Exception:
            LOG.debug("Failed to read page title", exc_info=True)
        return page.url, title

    async def _expired_session_cleanup_loop(self) -> None:
        while True:
            try:
                await self.cleanup_expired_sessions()
            except asyncio.CancelledError:
                raise
            except Exception:
                LOG.exception("Expired Playwright session cleanup failed")

            await asyncio.sleep(EXPIRED_SESSION_CLEANUP_INTERVAL_SECONDS)

    def _is_session_expired(self, browser_session: PersistentBrowserSession, now: datetime) -> bool:
        if not browser_session.timeout_minutes:
            return False

        starts_at = self._to_utc_naive(browser_session.started_at or browser_session.created_at)
        return starts_at + timedelta(minutes=browser_session.timeout_minutes) <= now

    def _to_utc_naive(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value

        return value.astimezone(timezone.utc).replace(tzinfo=None)


playwright_session_service = PlaywrightSessionService()
