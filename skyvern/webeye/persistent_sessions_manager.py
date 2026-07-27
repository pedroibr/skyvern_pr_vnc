from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import floor
from urllib.parse import urlparse

import structlog
from playwright._impl._errors import TargetClosedError

from skyvern.config import settings
from skyvern.exceptions import BrowserSessionNotRenewable, MissingBrowserAddressError
from skyvern.forge import app
from skyvern.forge.sdk.db.agent_db import AgentDB
from skyvern.forge.sdk.db.polls import wait_on_persistent_browser_address
from skyvern.forge.sdk.schemas.persistent_browser_sessions import (
    Extensions,
    PersistentBrowserSession,
    PersistentBrowserSessionStatus,
    is_final_status,
)
from skyvern.schemas.runs import ProxyLocationInput
from skyvern.webeye.browser_state import BrowserState

LOG = structlog.get_logger()


@dataclass
class BrowserSession:
    browser_state: BrowserState


@dataclass(frozen=True)
class LocalBrowserResources:
    slot: int
    display: str
    cdp_port: int
    vnc_port: int
    ws_port: int
    browser_address: str
    ip_address: str


async def validate_session_for_renewal(
    database: AgentDB,
    session_id: str,
    organization_id: str,
) -> tuple[PersistentBrowserSession, datetime, int]:
    """
    Validate a specific browser session for renewal. Otherwise raise.
    """

    browser_session = await database.get_persistent_browser_session(
        session_id=session_id,
        organization_id=organization_id,
    )

    if not browser_session:
        LOG.warning(
            "Attempted to renew non-existent browser session",
            browser_session_id=session_id,
            organization_id=organization_id,
        )
        raise BrowserSessionNotRenewable("Browser session does not exist", session_id)

    if browser_session.completed_at is not None:
        LOG.warning(
            "Attempted to renew completed browser session",
            browser_session_id=session_id,
            organization_id=organization_id,
        )
        raise BrowserSessionNotRenewable("Browser session has already completed", session_id)

    if browser_session.started_at is None or browser_session.timeout_minutes is None:
        LOG.warning(
            "Attempted to renew browser session that has not started yet",
            browser_session_id=session_id,
            organization_id=organization_id,
        )
        raise BrowserSessionNotRenewable("Browser session has not started yet", session_id)

    if browser_session.status not in [
        PersistentBrowserSessionStatus.created,
        PersistentBrowserSessionStatus.retry,
        PersistentBrowserSessionStatus.running,
    ]:
        LOG.warning(
            "Attempted to renew browser session that is not in the 'created', 'retry' or 'running' state",
            browser_session_id=session_id,
            organization_id=organization_id,
        )
        raise BrowserSessionNotRenewable(
            "Browser session is not in the 'created', 'retry' or 'running' state", session_id
        )

    started_at_utc = (
        browser_session.started_at.replace(tzinfo=timezone.utc)
        if browser_session.started_at.tzinfo is None
        else browser_session.started_at
    )

    return browser_session, started_at_utc, browser_session.timeout_minutes


async def renew_session(database: AgentDB, session_id: str, organization_id: str) -> PersistentBrowserSession:
    """
    Renew a specific browser session, if it is deemed renewable.
    """

    browser_session, started_at_utc, current_timeout_minutes = await validate_session_for_renewal(
        database,
        organization_id=organization_id,
        session_id=session_id,
    )

    right_now = datetime.now(timezone.utc)
    current_timeout_datetime = started_at_utc + timedelta(minutes=float(current_timeout_minutes))
    minutes_left = (current_timeout_datetime - right_now).total_seconds() / 60

    if minutes_left >= settings.DEBUG_SESSION_TIMEOUT_THRESHOLD_MINUTES:
        new_timeout_datetime = right_now + timedelta(minutes=settings.DEBUG_SESSION_TIMEOUT_MINUTES)
        minutes_diff = floor((new_timeout_datetime - current_timeout_datetime).total_seconds() / 60)
        new_timeout_minutes = current_timeout_minutes + minutes_diff

        browser_session = await database.update_persistent_browser_session(
            session_id,
            organization_id=organization_id,
            timeout_minutes=new_timeout_minutes,
        )

        LOG.info(
            f"Extended browser session by {minutes_diff} minute(s)",
            minutes_diff=minutes_diff,
            session_id=session_id,
            organization_id=organization_id,
        )

        return browser_session

    raise BrowserSessionNotRenewable("Session has expired", session_id)


async def update_status(
    db: AgentDB, session_id: str, organization_id: str, status: str
) -> PersistentBrowserSession | None:
    persistent_browser_session = await db.get_persistent_browser_session(session_id, organization_id)

    if not persistent_browser_session:
        LOG.warning(
            "Cannot update browser session status, browser session not found in database",
            organization_id=organization_id,
            session_id=session_id,
            desired_status=status,
        )
        return None

    if is_final_status(status):
        if is_final_status(persistent_browser_session.status):
            LOG.warning(
                "Attempted to update browser session status to a final status when it is already final",
                browser_session_id=session_id,
                organization_id=organization_id,
                desired_status=status,
                current_status=persistent_browser_session.status,
            )
            return None

    LOG.info(
        "Updating browser session status",
        browser_session_id=session_id,
        organization_id=organization_id,
        browser_status=status,
    )
    persistent_browser_session = await db.update_persistent_browser_session(
        session_id,
        status=status,
        organization_id=organization_id,
    )

    return persistent_browser_session


class PersistentSessionsManager:
    instance: PersistentSessionsManager | None = None
    _browser_sessions: dict[str, BrowserSession] = dict()
    database: AgentDB
    _local_resources: dict[str, LocalBrowserResources] = dict()
    _local_slot_assignments: dict[int, str] = dict()
    _local_alloc_lock: asyncio.Lock = asyncio.Lock()

    def __new__(cls, database: AgentDB) -> PersistentSessionsManager:
        if cls.instance is None:
            new_instance = super().__new__(cls)
            cls.instance = new_instance
            cls.instance.database = database
            return new_instance

        cls.instance.database = database
        return cls.instance

    def _local_sessions_enabled(self) -> bool:
        return settings.ENV == "local" and settings.LOCAL_BROWSER_SESSION_SLOTS > 0

    def get_local_browser_resources(self, session_id: str) -> LocalBrowserResources | None:
        return self._local_resources.get(session_id)

    async def get_or_allocate_local_browser_resources(
        self, session_id: str, organization_id: str
    ) -> LocalBrowserResources:
        if not self._local_sessions_enabled():
            raise RuntimeError("Local browser session resources are not enabled.")

        async with self._local_alloc_lock:
            existing = self._local_resources.get(session_id)
            if existing:
                return existing

            persistent_session = await self.database.get_persistent_browser_session(session_id, organization_id)
            if persistent_session and persistent_session.browser_address:
                parsed = urlparse(persistent_session.browser_address)
                if parsed.hostname in {"localhost", "127.0.0.1"} and parsed.port is not None:
                    slot = parsed.port - settings.LOCAL_BROWSER_BASE_CDP_PORT
                    if 0 <= slot < settings.LOCAL_BROWSER_SESSION_SLOTS:
                        display_num = settings.LOCAL_BROWSER_BASE_DISPLAY + slot
                        vnc_port = settings.LOCAL_BROWSER_BASE_VNC_PORT + slot
                        ws_port = settings.LOCAL_BROWSER_BASE_WS_PORT + slot
                        resources = LocalBrowserResources(
                            slot=slot,
                            display=f":{display_num}",
                            cdp_port=parsed.port,
                            vnc_port=vnc_port,
                            ws_port=ws_port,
                            browser_address=persistent_session.browser_address,
                            ip_address=persistent_session.ip_address or "127.0.0.1",
                        )
                        self._local_resources[session_id] = resources
                        self._local_slot_assignments[slot] = session_id
                        LOG.info(
                            "Reusing local browser resources from stored session",
                            browser_session_id=session_id,
                            display=resources.display,
                            cdp_port=resources.cdp_port,
                            vnc_port=resources.vnc_port,
                            ws_port=resources.ws_port,
                        )
                        return resources

            used_slots: set[int] = set()
            unfinished_local_sessions = await self.database.get_unfinished_local_persistent_browser_sessions(
                organization_id
            )
            for active in unfinished_local_sessions:
                if not active.browser_address or active.persistent_browser_session_id == session_id:
                    continue
                parsed = urlparse(active.browser_address)
                if parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.port is None:
                    continue
                slot = parsed.port - settings.LOCAL_BROWSER_BASE_CDP_PORT
                if 0 <= slot < settings.LOCAL_BROWSER_SESSION_SLOTS:
                    used_slots.add(slot)

            for slot in range(settings.LOCAL_BROWSER_SESSION_SLOTS):
                if slot in self._local_slot_assignments or slot in used_slots:
                    continue
                display_num = settings.LOCAL_BROWSER_BASE_DISPLAY + slot
                cdp_port = settings.LOCAL_BROWSER_BASE_CDP_PORT + slot
                vnc_port = settings.LOCAL_BROWSER_BASE_VNC_PORT + slot
                ws_port = settings.LOCAL_BROWSER_BASE_WS_PORT + slot
                resources = LocalBrowserResources(
                    slot=slot,
                    display=f":{display_num}",
                    cdp_port=cdp_port,
                    vnc_port=vnc_port,
                    ws_port=ws_port,
                    browser_address=f"http://localhost:{cdp_port}",
                    ip_address="127.0.0.1",
                )
                self._local_resources[session_id] = resources
                self._local_slot_assignments[slot] = session_id
                LOG.info(
                    "Allocated local browser resources",
                    browser_session_id=session_id,
                    display=resources.display,
                    cdp_port=resources.cdp_port,
                    vnc_port=resources.vnc_port,
                    ws_port=resources.ws_port,
                )
                return resources

        raise RuntimeError("No available local browser session slots.")

    def release_local_browser_resources(self, session_id: str) -> None:
        resources = self._local_resources.pop(session_id, None)
        if not resources:
            return
        self._local_slot_assignments.pop(resources.slot, None)
        LOG.info(
            "Released local browser resources",
            browser_session_id=session_id,
            display=resources.display,
            cdp_port=resources.cdp_port,
            vnc_port=resources.vnc_port,
            ws_port=resources.ws_port,
        )

    def watch_session_pool(self) -> None:
        return None

    async def begin_session(
        self,
        *,
        browser_session_id: str,
        runnable_type: str,
        runnable_id: str,
        organization_id: str,
    ) -> None:
        """
        Attempt to begin a session.

        TODO: cloud-side, temporal and ECS fargate are used to effect the session. These tools are not presently
        available OSS-side.
        """

        LOG.info("Begin browser session", browser_session_id=browser_session_id)

        persistent_browser_session = await self.database.get_persistent_browser_session(
            browser_session_id, organization_id
        )

        if persistent_browser_session is None:
            raise Exception(f"Persistent browser session not found for {browser_session_id}")

        await self.occupy_browser_session(
            session_id=browser_session_id,
            runnable_type=runnable_type,
            runnable_id=runnable_id,
            organization_id=organization_id,
        )

        LOG.info("Browser session begin", browser_session_id=browser_session_id)

    async def get_browser_address(self, session_id: str, organization_id: str) -> str:
        address = await wait_on_persistent_browser_address(self.database, session_id, organization_id)

        if address is None:
            raise MissingBrowserAddressError(session_id)

        return address

    async def get_session_by_runnable_id(
        self, runnable_id: str, organization_id: str
    ) -> PersistentBrowserSession | None:
        """Get a specific browser session by runnable ID."""
        return await self.database.get_persistent_browser_session_by_runnable_id(runnable_id, organization_id)

    async def get_active_sessions(self, organization_id: str) -> list[PersistentBrowserSession]:
        """Get all active sessions for an organization."""
        return await self.database.get_active_persistent_browser_sessions(organization_id)

    async def get_browser_state(self, session_id: str, organization_id: str | None = None) -> BrowserState | None:
        """Get a specific browser session's state by session ID."""
        browser_session = self._browser_sessions.get(session_id)
        return browser_session.browser_state if browser_session else None

    async def set_browser_state(self, session_id: str, browser_state: BrowserState) -> None:
        browser_session = BrowserSession(browser_state=browser_state)
        self._browser_sessions[session_id] = browser_session

    async def get_session(self, session_id: str, organization_id: str) -> PersistentBrowserSession | None:
        """Get a specific browser session by session ID."""
        return await self.database.get_persistent_browser_session(session_id, organization_id)

    async def create_session(
        self,
        organization_id: str,
        browser_profile_id: str | None = None,
        storage_connection_id: str | None = None,
        runnable_id: str | None = None,
        runnable_type: str | None = None,
        timeout_minutes: int | None = None,
        proxy_location: ProxyLocationInput = None,
        proxy_url: str | None = None,
        extensions: list[Extensions] | None = None,
    ) -> PersistentBrowserSession:
        """Create a new browser session for an organization and return its ID with the browser state."""

        LOG.info(
            "Creating new browser session",
            organization_id=organization_id,
        )

        browser_session_db = await self.database.create_persistent_browser_session(
            organization_id=organization_id,
            browser_profile_id=browser_profile_id,
            storage_connection_id=storage_connection_id,
            runnable_type=runnable_type,
            runnable_id=runnable_id,
            timeout_minutes=timeout_minutes,
            proxy_location=proxy_location,
            proxy_url=proxy_url,
            extensions=extensions,
        )

        return browser_session_db

    async def occupy_browser_session(
        self,
        session_id: str,
        runnable_type: str,
        runnable_id: str,
        organization_id: str,
    ) -> None:
        """Occupy a specific browser session."""
        await self.database.occupy_persistent_browser_session(
            session_id=session_id,
            runnable_type=runnable_type,
            runnable_id=runnable_id,
            organization_id=organization_id,
        )

    async def renew_or_close_session(self, session_id: str, organization_id: str) -> PersistentBrowserSession:
        try:
            return await renew_session(self.database, session_id, organization_id)
        except BrowserSessionNotRenewable:
            await self.close_session(organization_id, session_id)
            raise

    async def update_status(
        self, session_id: str, organization_id: str, status: str
    ) -> PersistentBrowserSession | None:
        return await update_status(self.database, session_id, organization_id, status)

    async def release_browser_session(self, session_id: str, organization_id: str) -> None:
        """Release a specific browser session."""
        await self.database.release_persistent_browser_session(session_id, organization_id)

    async def close_session(self, organization_id: str, browser_session_id: str) -> None:
        """Close a specific browser session."""
        browser_session = self._browser_sessions.get(browser_session_id)
        persistent_session = await self.database.get_persistent_browser_session(browser_session_id, organization_id)
        if browser_session:
            LOG.info(
                "Closing browser session",
                organization_id=organization_id,
                session_id=browser_session_id,
            )

            browser_artifacts = browser_session.browser_state.browser_artifacts
            self._browser_sessions.pop(browser_session_id, None)

            try:
                await browser_session.browser_state.close()
            except TargetClosedError:
                LOG.info(
                    "Browser context already closed",
                    organization_id=organization_id,
                    session_id=browser_session_id,
                )
            except Exception:
                LOG.warning(
                    "Error while closing browser session",
                    organization_id=organization_id,
                    session_id=browser_session_id,
                    exc_info=True,
                )

            if browser_artifacts and browser_artifacts.browser_session_dir:
                if persistent_session and persistent_session.browser_profile_id:
                    try:
                        await app.STORAGE.store_browser_profile(
                            organization_id=organization_id,
                            profile_id=persistent_session.browser_profile_id,
                            directory=browser_artifacts.browser_session_dir,
                        )
                        LOG.info(
                            "Persisted browser profile changes from session",
                            browser_session_id=browser_session_id,
                            browser_profile_id=persistent_session.browser_profile_id,
                            organization_id=organization_id,
                        )
                    except Exception:
                        LOG.exception(
                            "Failed to persist browser profile changes from session",
                            browser_session_id=browser_session_id,
                            browser_profile_id=persistent_session.browser_profile_id,
                            organization_id=organization_id,
                        )

                try:
                    await app.STORAGE.store_browser_profile(
                        organization_id=organization_id,
                        profile_id=browser_session_id,
                        directory=browser_artifacts.browser_session_dir,
                    )
                    LOG.info(
                        "Exported browser session profile",
                        browser_session_id=browser_session_id,
                        organization_id=organization_id,
                    )
                except Exception:
                    LOG.exception(
                        "Failed to export browser session profile",
                        browser_session_id=browser_session_id,
                        organization_id=organization_id,
                    )
        else:
            LOG.info(
                "Browser session not found in memory, marking as deleted in database",
                organization_id=organization_id,
                session_id=browser_session_id,
            )

        if self._local_sessions_enabled():
            self.release_local_browser_resources(browser_session_id)

        try:
            await self.database.clear_persistent_browser_session_browser_address(
                browser_session_id, organization_id
            )
        except Exception:
            LOG.warning(
                "Failed to clear browser session address",
                organization_id=organization_id,
                session_id=browser_session_id,
                exc_info=True,
            )

        await self.database.close_persistent_browser_session(browser_session_id, organization_id)

    async def close_all_sessions(self, organization_id: str) -> None:
        """Close all browser sessions for an organization."""
        browser_sessions = await self.database.get_active_persistent_browser_sessions(organization_id)
        for browser_session in browser_sessions:
            await self.close_session(organization_id, browser_session.persistent_browser_session_id)

    @classmethod
    async def close(cls) -> None:
        """Close all browser sessions across all organizations."""
        LOG.info("Closing PersistentSessionsManager")
        if cls.instance:
            active_sessions = await cls.instance.database.get_all_active_persistent_browser_sessions()
            for db_session in active_sessions:
                await cls.instance.close_session(db_session.organization_id, db_session.persistent_browser_session_id)
        LOG.info("PersistentSessionsManager is closed")
