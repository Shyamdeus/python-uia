import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from playwright.async_api import ElementHandle, Error, Page
from playwright.async_api import TimeoutError as BrowserTimeout

from .models import (
    ActionResult,
    Capability,
    Element,
    ErrorCode,
    Expectation,
    Inventory,
    InventoryDiff,
    UIAError,
)
from .registry import Registry


class UIAPage:
    def __init__(
        self,
        page: Page,
        operation: asyncio.Lock,
        session_id: str,
        profile_id: str | None,
        timeout_ms: int,
    ) -> None:
        self.page_id = uuid4().hex
        self.session_id = session_id
        self._page = page
        self._operation = operation
        self._timeout_ms = timeout_ms
        self._registry = Registry(page, self.page_id, session_id, profile_id)
        self._closed = False

    @property
    def url(self) -> str:
        return self._page.url

    def _ensure_open(self) -> None:
        if self._closed or self._page.is_closed():
            raise UIAError(ErrorCode.PAGE_CLOSED, "This page is closed.")

    async def goto(self, url: str) -> None:
        location = urlsplit(url)
        if location.scheme not in ("http", "https") or not location.hostname:
            raise ValueError("Navigation requires an HTTP or HTTPS URL.")
        async with self._operation:
            self._ensure_open()
            try:
                await self._page.goto(url, wait_until="domcontentloaded", timeout=self._timeout_ms)
            except BrowserTimeout as exc:
                raise UIAError(ErrorCode.ACTION_TIMEOUT, "Navigation timed out.") from exc
            except Error as exc:
                raise UIAError(ErrorCode.ACTION_FAILED, "Navigation failed.") from exc

    async def scan(self, *, fresh: bool = False) -> Inventory:
        async with self._operation:
            self._ensure_open()
            try:
                async with asyncio.timeout(self._timeout_ms / 1000):
                    return await self._registry.scan(fresh)
            except TimeoutError as exc:
                raise UIAError(ErrorCode.ACTION_TIMEOUT, "Discovery timed out.") from exc

    async def find(
        self,
        *,
        role: str | None = None,
        name: str | None = None,
        scope: str | None = None,
    ) -> Element:
        if role is None and name is None and scope is None:
            raise ValueError("Provide a role, name, or scope.")
        inventory = await self.scan()
        matches = [
            item
            for item in inventory.elements
            if (role is None or item.role == role)
            and (name is None or item.name == name)
            and (scope is None or item.scope == scope)
        ]
        if len(matches) > 1:
            raise UIAError(
                ErrorCode.AMBIGUOUS_ELEMENT, "Several controls match. Supply a narrower scope."
            )
        if not matches:
            raise UIAError(ErrorCode.ELEMENT_NOT_FOUND, "No actionable control matches.")
        return matches[0]

    async def wait_for(self, expect: Expectation) -> None:
        async with self._operation:
            self._ensure_open()
            try:
                async with asyncio.timeout(self._timeout_ms / 1000):
                    await self._verify(expect)
            except TimeoutError as exc:
                raise UIAError(
                    ErrorCode.VERIFICATION_FAILED, "The expected page state did not appear."
                ) from exc

    async def _verify(self, expected: Expectation) -> None:
        text = expected.visible_text
        while True:
            self._ensure_open()
            right_url = expected.url is None or self.url == expected.url
            if right_url:
                if text is None:
                    return
                for frame in self._page.frames:
                    with suppress(Error):
                        visible = frame.get_by_text(text, exact=True).filter(visible=True)
                        if await visible.count():
                            return
            await asyncio.sleep(0.05)

    async def changes(self, *, interval: float = 0.25) -> AsyncIterator[InventoryDiff]:
        if interval <= 0:
            raise ValueError("The scan interval must be positive.")
        previous: dict[str, Element] = {}
        revision = -1
        while not self._closed and not self._page.is_closed():
            inventory = await self.scan()
            if inventory.revision != revision:
                current = {element.uia_id: element for element in inventory.elements}
                yield InventoryDiff(
                    revision=inventory.revision,
                    added=tuple(item for key, item in current.items() if key not in previous),
                    updated=tuple(
                        item
                        for key, item in current.items()
                        if key in previous and item != previous[key]
                    ),
                    removed=tuple(key for key in previous if key not in current),
                )
                previous = current
                revision = inventory.revision
            await asyncio.sleep(interval)

    async def click(self, uia_id: str, *, expect: Expectation | None = None) -> ActionResult:
        return await self._act(Capability.CLICK, uia_id, expect=expect)

    async def fill(
        self, uia_id: str, value: str, *, expect: Expectation | None = None
    ) -> ActionResult:
        return await self._act(Capability.FILL, uia_id, value, expect=expect)

    async def select(
        self, uia_id: str, value: str, *, expect: Expectation | None = None
    ) -> ActionResult:
        return await self._act(Capability.SELECT, uia_id, value, expect=expect)

    async def check(
        self, uia_id: str, checked: bool = True, *, expect: Expectation | None = None
    ) -> ActionResult:
        return await self._act(Capability.CHECK, uia_id, checked, expect=expect)

    async def press(
        self, uia_id: str, key: str, *, expect: Expectation | None = None
    ) -> ActionResult:
        return await self._act(Capability.PRESS, uia_id, key, expect=expect)

    async def _act(
        self,
        action: Capability,
        uia_id: str,
        value: str | bool | None = None,
        *,
        expect: Expectation | None,
    ) -> ActionResult:
        started = monotonic()
        deadline = started + self._timeout_ms / 1000
        status: Literal["verified", "executed", "unverified", "failed"] = "failed"
        error_code = None
        evidence: list[str] = []
        attempted = False
        verifying = False
        try:
            async with asyncio.timeout_at(
                asyncio.get_running_loop().time() + self._timeout_ms / 1000
            ):
                async with self._operation:
                    self._ensure_open()
                    element, target = await self._registry.resolve(uia_id)
                    try:
                        if action not in element.capabilities:
                            raise UIAError(
                                ErrorCode.UNSUPPORTED_ACTION,
                                "The control does not support this action.",
                            )
                        attempted = True
                        browser_timeout = max(1.0, (deadline - monotonic()) * 1000)
                        await self._perform(target, action, value, browser_timeout)
                        verifying = True
                        observed = await self._readback(target, action, value)
                        if observed:
                            evidence.append(observed)
                        if expect is not None:
                            await self._verify(expect)
                            if expect.visible_text is not None:
                                evidence.append("visible_text")
                            if expect.url is not None:
                                evidence.append("url")
                        status = "verified" if evidence else "executed"
                    finally:
                        with suppress(Error):
                            await target.dispose()
        except UIAError as exc:
            status = "unverified" if attempted else "failed"
            error_code = exc.code
        except (TimeoutError, BrowserTimeout):
            status = "unverified" if attempted else "failed"
            error_code = ErrorCode.VERIFICATION_FAILED if verifying else ErrorCode.ACTION_TIMEOUT
        except Error:
            status = "unverified" if attempted else "failed"
            error_code = ErrorCode.VERIFICATION_FAILED if verifying else ErrorCode.ACTION_FAILED

        return ActionResult(
            action_id=uuid4().hex,
            action=action,
            uia_id=uia_id,
            status=status,
            error_code=error_code,
            evidence=tuple(evidence),
            revision=self._registry.inventory.revision,
            duration_ms=(monotonic() - started) * 1000,
        )

    @staticmethod
    async def _perform(
        target: ElementHandle, action: Capability, value: str | bool | None, timeout: float
    ) -> None:
        match action:
            case Capability.CLICK:
                await target.click(timeout=timeout)
            case Capability.FILL:
                await target.fill(str(value), timeout=timeout)
            case Capability.SELECT:
                await target.select_option(value=str(value), timeout=timeout)
            case Capability.CHECK:
                await target.set_checked(bool(value), timeout=timeout)
            case Capability.PRESS:
                await target.press(str(value), timeout=timeout)

    @staticmethod
    async def _readback(
        target: ElementHandle, action: Capability, value: str | bool | None
    ) -> str | None:
        match action:
            case Capability.FILL:
                matches = await target.evaluate(
                    "(el, text) => el.isConnected && "
                    "(el.isContentEditable ? el.innerText : el.value) === text",
                    value,
                )
                evidence = "field_value"
            case Capability.SELECT:
                matches = await target.evaluate(
                    "(el, value) => el.isConnected && el.value === value", value
                )
                evidence = "selected_value"
            case Capability.CHECK:
                matches = await target.evaluate(
                    "(el, checked) => el.isConnected && el.checked === checked", value
                )
                evidence = "checked_state"
            case _:
                return None
        if not matches:
            raise UIAError(
                ErrorCode.VERIFICATION_FAILED, "The control value could not be verified."
            )
        return evidence

    async def close(self) -> None:
        async with self._operation:
            await self._close()

    async def _close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self._registry.close()
        finally:
            if not self._page.is_closed():
                await self._page.close()
