from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ErrorCode(StrEnum):
    STALE_ELEMENT = "STALE_ELEMENT"
    AMBIGUOUS_ELEMENT = "AMBIGUOUS_ELEMENT"
    ELEMENT_NOT_FOUND = "ELEMENT_NOT_FOUND"
    UNSUPPORTED_ACTION = "UNSUPPORTED_ACTION"
    ACTION_TIMEOUT = "ACTION_TIMEOUT"
    ACTION_FAILED = "ACTION_FAILED"
    SCAN_FAILED = "SCAN_FAILED"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    PAGE_CLOSED = "PAGE_CLOSED"
    SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
    PROFILE_NOT_FOUND = "PROFILE_NOT_FOUND"
    PROFILE_IN_USE = "PROFILE_IN_USE"
    PROFILE_EXISTS = "PROFILE_EXISTS"
    STATE_UNAVAILABLE = "STATE_UNAVAILABLE"


class UIAError(RuntimeError):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


NavigationOutcome = Literal[
    "loaded",
    "challenge",
    "authentication_required",
    "access_denied",
    "rate_limited",
    "http_error",
    "no_response",
]


class NavigationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str
    status: int | None
    outcome: NavigationOutcome
    server: str | None = None
    retry_after: str | None = None


class Capability(StrEnum):
    CLICK = "click"
    FILL = "fill"
    SELECT = "select"
    CHECK = "check"
    PRESS = "press"
    UPLOAD = "upload"


class Bounds(BaseModel):
    model_config = ConfigDict(frozen=True)

    x: float
    y: float
    width: float
    height: float


class Element(BaseModel):
    model_config = ConfigDict(frozen=True)

    uia_id: str
    session_id: str
    profile_id: str | None
    page_id: str
    frame_id: str
    document_epoch: str
    role: str
    name: str
    scope: str | None
    capabilities: tuple[Capability, ...]
    bounds: Bounds
    in_viewport: bool
    hit_testable: bool | None
    visually_rendered: bool = True


class Inventory(BaseModel):
    model_config = ConfigDict(frozen=True)

    page_id: str
    session_id: str
    revision: int
    elements: tuple[Element, ...]
    skipped_frames: int = 0


class InventoryDiff(BaseModel):
    model_config = ConfigDict(frozen=True)

    revision: int
    added: tuple[Element, ...]
    updated: tuple[Element, ...]
    removed: tuple[str, ...]


class VisibleControl(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=240)
    scope: str | None = Field(default=None, max_length=240)


class Expectation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    visible_text: str | None = Field(default=None, min_length=1, max_length=500)
    url: str | None = Field(default=None, min_length=1, max_length=2048)
    visible_control: VisibleControl | None = None

    @model_validator(mode="after")
    def validate_conditions(self) -> "Expectation":
        if self.visible_text is None and self.url is None and self.visible_control is None:
            raise ValueError("Provide visible_text, url, or visible_control.")
        return self


class ActionResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    action_id: str
    uia_id: str
    action: Capability
    status: Literal["verified", "executed", "unverified", "failed"]
    duration_ms: float
    revision: int
    evidence: tuple[str, ...] = ()
    error_code: ErrorCode | None = None

    @property
    def verified(self) -> bool:
        return self.status == "verified"

    def require_verified(self) -> "ActionResult":
        if not self.verified:
            raise UIAError(
                self.error_code or ErrorCode.VERIFICATION_FAILED,
                f"{self.action} did not produce a verified outcome ({self.status}).",
            )
        return self


class Profile(BaseModel):
    model_config = ConfigDict(frozen=True)

    profile_id: str
    alias: str


class SessionInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    session_id: str
    profile_id: str | None


class JobResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    job_id: str
    profile_id: str
    status: Literal["completed", "failed", "cancelled"]
    value: object = None
    error_code: ErrorCode | None = None
