from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import shutil
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import structlog
from fastapi import HTTPException
from jose import JWTError, jwt
from playwright.async_api import Page

from skyvern.config import settings
from skyvern.forge import app
from skyvern.forge.sdk.api.llm.schema_validator import validate_and_fill_extraction_result
from skyvern.forge.sdk.core import skyvern_context
from skyvern.forge.sdk.core.skyvern_context import SkyvernContext
from skyvern.forge.sdk.schemas.persistent_browser_sessions import PersistentBrowserSession
from skyvern.schemas.playwright_sessions import (
    CreatePlaywrightSessionRequest,
    ExtractPaginationConfig,
    PlaywrightActionRequest,
    PlaywrightActionResponse,
    PlaywrightSessionResponse,
    PublicPlaywrightSessionResponse,
)
from skyvern.services.storage_connection_service import storage_connection_service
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
        profile = None
        if request.browser_profile_id:
            profile = await app.DATABASE.get_browser_profile(
                profile_id=request.browser_profile_id,
                organization_id=organization_id,
            )
            if not profile:
                raise HTTPException(status_code=404, detail=f"Browser profile {request.browser_profile_id} not found")
            proxy_url = proxy_url or profile.proxy_url

        storage_connection_id = await storage_connection_service.resolve_connection_id(
            organization_id=organization_id,
            requested_connection_id=request.storage_connection_id,
            browser_profile=profile,
        )

        browser_session = await app.PERSISTENT_SESSIONS_MANAGER.create_session(
            organization_id=organization_id,
            browser_profile_id=request.browser_profile_id,
            storage_connection_id=storage_connection_id,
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
                result = await self._execute_action(page, request, browser_session)
            current_url, title = await self._page_identity(page)
            screenshot_base64 = result if request.action == "screenshot" else None
            snapshot = result if request.action == "snapshot" else None
            action_result = None if request.action in {"screenshot", "snapshot"} else result
            download_url = (
                result.get("download_url") if request.action == "download" and isinstance(result, dict) else None
            )
            return PlaywrightActionResponse(
                action=request.action,
                status="success",
                current_url=current_url,
                title=title,
                result=action_result,
                download_url=download_url,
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

    async def _execute_action(
        self,
        page: Page,
        request: PlaywrightActionRequest,
        browser_session: PersistentBrowserSession,
    ) -> Any:
        if request.action == "goto":
            if not request.url:
                raise ValueError("goto requires url")
            response = await page.goto(request.url, timeout=request.timeout_ms)
            await page.wait_for_load_state("domcontentloaded", timeout=request.timeout_ms)
            return {"status": response.status if response else None, "url": page.url}

        if request.action == "click":
            await self._click(page, request)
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

        if request.action == "extract":
            return await self._execute_extract(page, request)

        if request.action == "download":
            return await self._execute_download(page, request, browser_session)

        raise ValueError(f"Unsupported action {request.action}")

    async def _click(self, page: Page, request: PlaywrightActionRequest) -> None:
        if request.selector:
            await page.locator(request.selector).click(
                button=request.button,
                click_count=request.click_count,
                timeout=request.timeout_ms,
            )
            return
        if request.x is None or request.y is None:
            raise ValueError(f"{request.action} requires selector or x/y")
        await page.mouse.click(request.x, request.y, button=request.button, click_count=request.click_count)

    async def _execute_download(
        self,
        page: Page,
        request: PlaywrightActionRequest,
        browser_session: PersistentBrowserSession,
    ) -> dict[str, Any]:
        if not browser_session.storage_connection_id:
            raise ValueError(
                "No storage connection is configured for this session. "
                "Choose a bucket when opening the session or configure a default bucket."
            )

        temp_dir = Path(tempfile.mkdtemp(prefix="skyvern_playwright_download_"))
        try:
            async with page.expect_download(timeout=request.timeout_ms) as download_info:
                await self._click(page, request)
            download = await download_info.value
            failure = await download.failure()
            if failure:
                raise RuntimeError(f"Browser download failed: {failure}")

            suggested_filename = download.suggested_filename or "download"
            local_path: Path | None = None
            try:
                browser_download_path = await download.path()
                if browser_download_path:
                    candidate = Path(browser_download_path)
                    if candidate.is_file() and candidate.stat().st_size > 0:
                        local_path = candidate
            except Exception:
                LOG.warning(
                    "Unable to resolve the browser download path; falling back to save_as",
                    browser_session_id=browser_session.persistent_browser_session_id,
                    exc_info=True,
                )

            if local_path is None:
                local_path = temp_dir / "payload"
                await download.save_as(local_path)

            response = await storage_connection_service.upload_browser_download(
                browser_session=browser_session,
                local_file_path=str(local_path),
                suggested_filename=suggested_filename,
                filename_override=request.filename,
            )
            return response.model_dump(mode="json")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    async def _execute_extract(self, page: Page, request: PlaywrightActionRequest) -> dict[str, Any]:
        if not request.instructions:
            raise ValueError("extract requires instructions")

        pagination = request.pagination or ExtractPaginationConfig(mode="none")
        resolved_mode, resolved_next_selector = await self._resolve_extract_pagination_mode(page, pagination)
        max_steps = self._extract_max_steps(pagination, resolved_mode)
        wait_seconds = pagination.wait_ms / 1000

        contexts: list[dict[str, Any]] = []
        seen_signatures: set[str] = set()
        stopped_reason = "completed"

        first_context = await self._collect_extract_context(page, request.selector, pagination.item_selector)
        contexts.append(first_context)
        self._add_context_signatures(first_context, seen_signatures, pagination.dedupe_by)

        if resolved_mode == "scroll":
            stopped_reason = await self._collect_scroll_extract_contexts(
                page=page,
                request=request,
                pagination=pagination,
                contexts=contexts,
                seen_signatures=seen_signatures,
                max_steps=max_steps,
                wait_seconds=wait_seconds,
            )
        elif resolved_mode == "click":
            stopped_reason = await self._collect_click_extract_contexts(
                page=page,
                request=request,
                pagination=pagination,
                contexts=contexts,
                seen_signatures=seen_signatures,
                max_steps=max_steps,
                wait_seconds=wait_seconds,
                next_selector=resolved_next_selector,
            )
        elif resolved_mode == "none":
            stopped_reason = "single_page"

        data = await self._extract_structured_data(
            instructions=request.instructions,
            schema=request.extract_schema,
            contexts=contexts,
        )
        item_count = self._count_context_items(contexts)

        return {
            "data": data,
            "pagination": {
                "requested_mode": pagination.mode,
                "resolved_mode": resolved_mode,
                "steps_attempted": max(len(contexts) - 1, 0),
                "pages_collected": len(contexts),
                "items_seen": item_count,
                "stopped_reason": stopped_reason,
            },
        }

    async def _collect_scroll_extract_contexts(
        self,
        *,
        page: Page,
        request: PlaywrightActionRequest,
        pagination: ExtractPaginationConfig,
        contexts: list[dict[str, Any]],
        seen_signatures: set[str],
        max_steps: int,
        wait_seconds: float,
    ) -> str:
        previous_position = await self._scroll_position(page)
        stopped_reason = "max_steps"

        for _ in range(max_steps):
            if request.selector:
                await page.locator(request.selector).evaluate(
                    "(element, delta) => element.scrollBy(delta.delta_x, delta.delta_y)",
                    {"delta_x": pagination.scroll_x, "delta_y": pagination.scroll_y},
                )
            else:
                await page.mouse.wheel(pagination.scroll_x, pagination.scroll_y)

            await asyncio.sleep(wait_seconds)
            context = await self._collect_extract_context(page, request.selector, pagination.item_selector)
            new_count = self._add_context_signatures(context, seen_signatures, pagination.dedupe_by)
            contexts.append(context)
            current_position = await self._scroll_position(page)

            if pagination.stop_when_no_new_items and new_count == 0:
                stopped_reason = "no_new_items"
                break
            if current_position == previous_position:
                stopped_reason = "end_of_scroll"
                break

            previous_position = current_position

        return stopped_reason

    async def _collect_click_extract_contexts(
        self,
        *,
        page: Page,
        request: PlaywrightActionRequest,
        pagination: ExtractPaginationConfig,
        contexts: list[dict[str, Any]],
        seen_signatures: set[str],
        max_steps: int,
        wait_seconds: float,
        next_selector: str | None,
    ) -> str:
        if not next_selector:
            raise ValueError("click pagination requires next_selector or an auto-detected next control")

        stopped_reason = "max_steps"
        previous_url = page.url

        for _ in range(max_steps):
            locator = page.locator(next_selector).first
            if await locator.count() == 0:
                stopped_reason = "next_not_found"
                break
            if not await self._locator_is_clickable(locator):
                stopped_reason = "next_disabled"
                break

            await locator.click(timeout=10_000)
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=10_000)
            except Exception:
                LOG.debug("Click pagination did not reach domcontentloaded before fallback wait", exc_info=True)
            await asyncio.sleep(wait_seconds)

            context = await self._collect_extract_context(page, request.selector, pagination.item_selector)
            new_count = self._add_context_signatures(context, seen_signatures, pagination.dedupe_by)
            contexts.append(context)

            if pagination.stop_when_no_new_items and new_count == 0 and page.url == previous_url:
                stopped_reason = "no_new_items"
                break

            previous_url = page.url

        return stopped_reason

    async def _resolve_extract_pagination_mode(
        self,
        page: Page,
        pagination: ExtractPaginationConfig,
    ) -> tuple[str, str | None]:
        if pagination.mode != "auto":
            return pagination.mode, pagination.next_selector

        if pagination.next_selector and await self._selector_is_clickable(page, pagination.next_selector):
            return "click", pagination.next_selector

        candidate_selector = await self._find_auto_next_selector(page)
        if candidate_selector:
            return "click", candidate_selector

        if await self._page_is_scrollable(page):
            return "scroll", None

        return "none", None

    async def _selector_is_clickable(self, page: Page, selector: str) -> bool:
        locator = page.locator(selector).first
        if await locator.count() == 0:
            return False
        return await self._locator_is_clickable(locator)

    async def _locator_is_clickable(self, locator: Any) -> bool:
        try:
            return await locator.is_visible(timeout=1000) and await locator.is_enabled(timeout=1000)
        except Exception:
            return False

    async def _find_auto_next_selector(self, page: Page) -> str | None:
        return await page.evaluate(
            """() => {
                const normalize = (value) => (value || '')
                    .toString()
                    .normalize('NFD')
                    .replace(/[\\u0300-\\u036f]/g, '')
                    .toLowerCase()
                    .trim();
                const keywords = [
                    'next',
                    'load more',
                    'show more',
                    'view more',
                    'see more',
                    'more',
                    'older',
                    'continue',
                    'proximo',
                    'proxima',
                    'seguinte',
                    'carregar mais',
                    'mostrar mais',
                    'ver mais',
                    'mais',
                    'pagina seguinte',
                    'continuar'
                ];
                const isVisible = (el) => {
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    return (
                        style.visibility !== 'hidden'
                        && style.display !== 'none'
                        && rect.width > 0
                        && rect.height > 0
                    );
                };
                const isDisabled = (el) => (
                    el.disabled
                    || el.getAttribute('aria-disabled') === 'true'
                    || el.getAttribute('disabled') !== null
                );
                const cssPath = (el) => {
                    if (el.id) return `#${CSS.escape(el.id)}`;
                    const parts = [];
                    let current = el;
                    while (current && current.nodeType === Node.ELEMENT_NODE && current !== document.body) {
                        let part = current.tagName.toLowerCase();
                        const parent = current.parentElement;
                        if (!parent) break;
                        const siblings = Array.from(parent.children).filter((child) => child.tagName === current.tagName);
                        if (siblings.length > 1) {
                            part += `:nth-of-type(${siblings.indexOf(current) + 1})`;
                        }
                        parts.unshift(part);
                        current = parent;
                    }
                    return parts.length ? parts.join(' > ') : null;
                };
                const controls = Array.from(document.querySelectorAll([
                    'a',
                    'button',
                    '[role="button"]',
                    'input[type="button"]',
                    'input[type="submit"]'
                ].join(',')));
                const scored = controls
                    .filter((el) => isVisible(el) && !isDisabled(el))
                    .map((el) => {
                        const rawText = [
                            el.innerText,
                            el.value,
                            el.getAttribute('aria-label'),
                            el.getAttribute('title'),
                            el.getAttribute('rel')
                        ].filter(Boolean).join(' ');
                        const text = normalize(rawText);
                        let score = 0;
                        if (normalize(el.getAttribute('rel')) === 'next') score += 100;
                        for (const keyword of keywords) {
                            if (text === keyword) score += 80;
                            else if (text.includes(keyword)) score += 50;
                        }
                        if (el.tagName.toLowerCase() === 'button') score += 5;
                        if (el.tagName.toLowerCase() === 'a' && el.href) score += 5;
                        return { selector: cssPath(el), score };
                    })
                    .filter((candidate) => candidate.selector && candidate.score >= 50)
                    .sort((a, b) => b.score - a.score);
                return scored[0]?.selector || null;
            }"""
        )

    async def _page_is_scrollable(self, page: Page) -> bool:
        return await page.evaluate(
            """() => {
                const root = document.scrollingElement || document.documentElement;
                return root.scrollHeight > window.innerHeight + 50;
            }"""
        )

    async def _scroll_position(self, page: Page) -> dict[str, int]:
        return await page.evaluate(
            """() => {
                const root = document.scrollingElement || document.documentElement;
                return {
                    x: Math.round(root.scrollLeft),
                    y: Math.round(root.scrollTop),
                    height: Math.round(root.scrollHeight),
                    viewport_height: Math.round(window.innerHeight)
                };
            }"""
        )

    async def _collect_extract_context(
        self,
        page: Page,
        selector: str | None,
        item_selector: str | None,
    ) -> dict[str, Any]:
        return await page.evaluate(
            """({ selector, itemSelector }) => {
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
                const textOf = (el, limit = 2000) => (
                    (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, limit)
                );
                const attr = (el, name) => el.getAttribute(name) || undefined;
                const summarizeElement = (el, limit = 4000) => {
                    const links = Array.from(el.querySelectorAll('a[href]')).slice(0, 20).map((link) => ({
                        text: textOf(link, 300),
                        href: link.href
                    }));
                    const images = Array.from(el.querySelectorAll('img')).slice(0, 20).map((img) => ({
                        alt: attr(img, 'alt'),
                        src: img.currentSrc || img.src
                    }));
                    return {
                        tag: el.tagName.toLowerCase(),
                        text: textOf(el, limit),
                        href: el.href || undefined,
                        aria_label: attr(el, 'aria-label'),
                        title: attr(el, 'title'),
                        links,
                        images,
                        html: el.outerHTML.slice(0, limit)
                    };
                };
                const rootCandidates = selector ? Array.from(document.querySelectorAll(selector)) : [document.body];
                const roots = rootCandidates.filter(Boolean).filter(visible);
                const root = roots[0] || document.body;
                const effectiveItemSelector = itemSelector || selector;
                const items = effectiveItemSelector
                    ? Array.from(document.querySelectorAll(effectiveItemSelector))
                        .filter(visible)
                        .slice(0, 200)
                        .map((el) => summarizeElement(el, 3000))
                    : [];
                const interactive = Array.from(root.querySelectorAll([
                    'a[href]',
                    'button',
                    'input',
                    'textarea',
                    'select',
                    '[role="button"]'
                ].join(',')))
                    .filter(visible)
                    .slice(0, 100)
                    .map((el) => summarizeElement(el, 1000));
                return {
                    url: window.location.href,
                    title: document.title,
                    text: textOf(root, 20000),
                    links: Array.from(root.querySelectorAll('a[href]')).slice(0, 200).map((link) => ({
                        text: textOf(link, 300),
                        href: link.href
                    })),
                    images: Array.from(root.querySelectorAll('img')).slice(0, 200).map((img) => ({
                        alt: attr(img, 'alt'),
                        src: img.currentSrc || img.src
                    })),
                    interactive,
                    items
                };
            }""",
            {"selector": selector, "itemSelector": item_selector},
        )

    async def _extract_structured_data(
        self,
        *,
        instructions: str,
        schema: dict[str, Any] | list | str | None,
        contexts: list[dict[str, Any]],
    ) -> Any:
        prompt = (
            "You are extracting structured data from browser page contexts collected with Playwright.\\n"
            "Return only valid JSON. Do not include markdown or explanatory text.\\n\\n"
            f"Extraction instructions:\\n{instructions}\\n\\n"
            f"Output JSON schema, if provided:\\n{json.dumps(schema, ensure_ascii=False, indent=2)}\\n\\n"
            "Collected page contexts, in navigation/scroll/click order:\\n"
            f"{json.dumps(contexts, ensure_ascii=False, indent=2)[:120000]}"
        )
        result = await app.EXTRACTION_LLM_API_HANDLER(
            prompt=prompt,
            prompt_name="playwright-extract",
        )
        if schema:
            result = validate_and_fill_extraction_result(extraction_result=result, schema=schema)
        return result

    def _extract_max_steps(self, pagination: ExtractPaginationConfig, resolved_mode: str) -> int:
        if pagination.max_steps is not None:
            return pagination.max_steps
        if resolved_mode == "none":
            return 0
        return 5

    def _add_context_signatures(
        self,
        context: dict[str, Any],
        seen_signatures: set[str],
        dedupe_by: str | None,
    ) -> int:
        candidates = context.get("items") or context.get("links") or []
        if not candidates:
            candidates = [{"text": context.get("text", ""), "url": context.get("url", "")}]

        new_count = 0
        for item in candidates:
            signature = self._context_item_signature(item, dedupe_by)
            if signature in seen_signatures:
                continue
            seen_signatures.add(signature)
            new_count += 1
        return new_count

    def _context_item_signature(self, item: dict[str, Any], dedupe_by: str | None) -> str:
        value: Any = item.get(dedupe_by) if dedupe_by else None
        if not value:
            links = item.get("links") or []
            images = item.get("images") or []
            value = {
                "text": item.get("text"),
                "href": item.get("href") or item.get("url"),
                "links": [link.get("href") for link in links[:5] if isinstance(link, dict)],
                "images": [image.get("src") for image in images[:5] if isinstance(image, dict)],
            }
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _count_context_items(self, contexts: list[dict[str, Any]]) -> int:
        return sum(len(context.get("items") or []) for context in contexts)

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
        storage_connection_id, storage_connection_name = await storage_connection_service.connection_summary(
            organization_id=browser_session.organization_id,
            storage_connection_id=browser_session.storage_connection_id,
        )
        app_url = (
            f"{settings.SKYVERN_APP_URL.rstrip('/')}/browser-session/{browser_session.persistent_browser_session_id}"
        )
        return PlaywrightSessionResponse(
            playwright_session_id=browser_session.persistent_browser_session_id,
            browser_session_id=browser_session.persistent_browser_session_id,
            organization_id=browser_session.organization_id,
            browser_profile_id=browser_session.browser_profile_id,
            storage_connection_id=storage_connection_id,
            storage_connection_name=storage_connection_name,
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
