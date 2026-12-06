from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from playwright.async_api import Error, Route


@dataclass(frozen=True)
class FilterPolicy:
    mode: Literal["compatibility", "balanced", "strict"] = "compatibility"
    blocked_hosts: tuple[str, ...] = ()
    allowed_hosts: tuple[str, ...] = ()
    blocked_resource_types: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.mode not in ("compatibility", "balanced", "strict"):
            raise ValueError("Unknown request filtering mode.")
        for host in (*self.allowed_hosts, *self.blocked_hosts):
            if not host.strip(".") or any(char in host for char in "/:@* "):
                raise ValueError("Filter hosts must be hostnames without schemes or wildcards.")

    @staticmethod
    def _matches(host: str, rules: tuple[str, ...]) -> bool:
        return any(
            host == rule or host.endswith("." + rule)
            for rule in (value.lower().strip(".") for value in rules)
        )

    async def route(self, route: Route) -> None:
        request = route.request
        url = urlsplit(request.url)
        host = (url.hostname or "").lower().rstrip(".")
        if url.scheme not in ("http", "https"):
            await route.continue_()
            return
        try:
            frame = request.frame
        except Error:
            frame = None
        if request.is_navigation_request() and (frame is None or frame.parent_frame is None):
            await route.continue_()
            return
        if self._matches(host, self.allowed_hosts):
            await route.continue_()
            return
        blocked = (
            self._matches(host, self.blocked_hosts)
            or request.resource_type in self.blocked_resource_types
        )
        if self.mode == "strict" and not blocked:
            while frame is not None and frame.parent_frame is not None:
                frame = frame.parent_frame
            top_host = (urlsplit(frame.url).hostname or "").lower().rstrip(".") if frame else ""
            blocked = host != top_host
        if blocked:
            await route.abort("blockedbyclient")
        else:
            await route.continue_()
