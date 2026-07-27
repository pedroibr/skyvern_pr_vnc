from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from skyvern.schemas.docs.doc_strings import PROXY_URL_DOC_STRING
from skyvern.schemas.runs import _is_valid_proxy_url


class BrowserProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    browser_profile_id: str
    organization_id: str
    name: str
    description: str | None = None
    proxy_url: str | None = None
    default_storage_connection_id: str | None = None
    openrouter_api_key: str | None = Field(default=None, exclude=True)
    created_at: datetime
    modified_at: datetime
    deleted_at: datetime | None = None

    @computed_field
    @property
    def has_openrouter_api_key(self) -> bool:
        return bool(self.openrouter_api_key)


class CreateBrowserProfileRequest(BaseModel):
    name: str = Field(..., description="Name for the browser profile")
    description: str | None = Field(None, description="Optional profile description")
    proxy_url: str | None = Field(
        default=None,
        description=PROXY_URL_DOC_STRING,
    )
    openrouter_api_key: str | None = Field(
        default=None,
        description="Optional default OpenRouter API key for runs that use this profile.",
    )
    default_storage_connection_id: str | None = Field(
        default=None,
        description="Optional default S3/R2 storage connection for browser downloads.",
    )
    browser_session_id: str | None = Field(
        default=None, description="Persistent browser session to convert into a profile"
    )
    workflow_run_id: str | None = Field(
        default=None, description="Workflow run whose persisted session should be captured"
    )

    @model_validator(mode="after")
    def _validate_source(self) -> "CreateBrowserProfileRequest":
        if bool(self.browser_session_id) == bool(self.workflow_run_id):
            raise ValueError("Provide either browser_session_id or workflow_run_id")
        return self

    @field_validator("proxy_url")
    @classmethod
    def validate_proxy_url(cls, proxy_url: str | None) -> str | None:
        if not proxy_url:
            return None
        if not _is_valid_proxy_url(proxy_url):
            raise ValueError("proxy_url must be a valid proxy URL (http/https/socks5)")
        return proxy_url

    @field_validator("openrouter_api_key")
    @classmethod
    def normalize_openrouter_api_key(cls, openrouter_api_key: str | None) -> str | None:
        if not openrouter_api_key:
            return None
        return openrouter_api_key.strip() or None


class UpdateBrowserProfileRequest(BaseModel):
    name: str = Field(..., description="Name for the browser profile")
    description: str | None = Field(None, description="Optional profile description")
    proxy_url: str | None = Field(
        default=None,
        description=PROXY_URL_DOC_STRING,
    )
    openrouter_api_key: str | None = Field(
        default=None,
        description="Optional replacement default OpenRouter API key for runs that use this profile.",
    )
    clear_openrouter_api_key: bool = Field(
        default=False,
        description="Clear the stored default OpenRouter API key for this profile.",
    )
    default_storage_connection_id: str | None = Field(
        default=None,
        description="Optional default S3/R2 storage connection for browser downloads.",
    )

    @field_validator("proxy_url")
    @classmethod
    def validate_proxy_url(cls, proxy_url: str | None) -> str | None:
        if not proxy_url:
            return None
        if not _is_valid_proxy_url(proxy_url):
            raise ValueError("proxy_url must be a valid proxy URL (http/https/socks5)")
        return proxy_url

    @field_validator("openrouter_api_key")
    @classmethod
    def normalize_openrouter_api_key(cls, openrouter_api_key: str | None) -> str | None:
        if not openrouter_api_key:
            return None
        return openrouter_api_key.strip() or None
