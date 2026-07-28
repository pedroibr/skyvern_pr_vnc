from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from skyvern.forge.sdk.schemas.persistent_browser_sessions import Extensions
from skyvern.schemas.docs.doc_strings import PROXY_LOCATION_DOC_STRING, PROXY_URL_DOC_STRING
from skyvern.schemas.runs import ProxyLocation


class CreatePlaywrightSessionRequest(BaseModel):
    browser_profile_id: str | None = Field(default=None, description="Browser profile to use for this session.")
    storage_connection_id: str | None = Field(
        default=None,
        description="Optional S3/R2 connection for downloads. Overrides profile and organization defaults.",
    )
    timeout: int | None = Field(default=60, ge=5, le=60 * 24, description="Session timeout in minutes.")
    proxy_location: ProxyLocation | None = Field(default=None, description=PROXY_LOCATION_DOC_STRING)
    proxy_url: str | None = Field(default=None, description=PROXY_URL_DOC_STRING)
    url: str | None = Field(default=None, description="Optional initial URL to navigate to.")
    extensions: list[Extensions] | None = Field(default=None, description="Browser extensions to install.")


class PlaywrightSessionResponse(BaseModel):
    playwright_session_id: str
    browser_session_id: str
    organization_id: str
    browser_profile_id: str | None = None
    storage_connection_id: str | None = None
    storage_connection_name: str | None = None
    browser_address: str | None = None
    app_url: str | None = None
    public_app_url: str | None = None
    current_url: str | None = None
    title: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    modified_at: datetime


class PublicPlaywrightSessionResponse(BaseModel):
    browser_session_id: str
    current_url: str | None = None
    title: str | None = None
    completed_at: datetime | None = None
    created_at: datetime
    modified_at: datetime


class ExtractPaginationConfig(BaseModel):
    mode: Literal["none", "auto", "scroll", "click"] = "none"
    max_steps: int | None = Field(default=None, ge=0, le=50)
    wait_ms: int = Field(default=1500, ge=0, le=30_000)
    item_selector: str | None = None
    next_selector: str | None = None
    dedupe_by: str | None = None
    stop_when_no_new_items: bool = True
    scroll_x: float = 0
    scroll_y: float = 800


class PlaywrightActionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    action: Literal[
        "goto",
        "click",
        "fill",
        "press",
        "type",
        "scroll",
        "mouse_move",
        "mouse_click",
        "wait_for_selector",
        "wait",
        "evaluate",
        "screenshot",
        "snapshot",
        "extract",
        "download",
    ]
    url: str | None = None
    selector: str | None = None
    text: str | None = None
    key: str | None = None
    expression: str | None = None
    arg: Any | None = None
    instructions: str | None = None
    extract_schema: dict[str, Any] | list | str | None = Field(default=None, alias="schema")
    pagination: ExtractPaginationConfig | None = None
    x: float | None = None
    y: float | None = None
    delta_x: float = 0
    delta_y: float = 800
    button: Literal["left", "right", "middle"] = "left"
    click_count: int = Field(default=1, ge=1, le=3)
    timeout_ms: int = Field(default=30_000, ge=100, le=300_000)
    wait_seconds: float = Field(default=1, ge=0, le=300)
    full_page: bool = True
    filename: str | None = Field(
        default=None,
        max_length=255,
        description="Optional filename override for the uploaded download.",
    )


class PlaywrightActionResponse(BaseModel):
    action: str
    status: Literal["success", "failed"]
    current_url: str | None = None
    title: str | None = None
    result: Any | None = None
    download_url: str | None = Field(
        default=None,
        description="Signed URL returned at the top level for a successful download action.",
    )
    screenshot_base64: str | None = None
    snapshot: dict[str, Any] | None = None
    error: str | None = None
