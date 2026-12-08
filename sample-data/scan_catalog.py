"""Collect one anonymous Python UIA inventory from each catalog entry."""

import argparse
import asyncio
import json
import re
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from capture import public_url, timestamp, write_inventory, write_json
from playwright.async_api import Error
from pydantic import BaseModel, Field, TypeAdapter

from python_uia import UIA, ErrorCode, Inventory, UIAError

CATALOG = Path(__file__).resolve().parent / "automation" / "catalog.json"
SIGNALS = {
    "credential_field": ("email", "e-mail", "password", "username", "phone number"),
    "account_entry": ("sign in", "log in", "log-in", "login", "sign-in"),
    "upload": ("upload", "select file", "choose file", "add photo", "add video", "attach file"),
    "compose_or_publish": (
        "create post",
        "new post",
        "compose",
        "publish",
        "create pin",
        "new video",
    ),
    "story": ("create story", "add to story", "new story"),
    "account_switch": (
        "switch account",
        "switch channel",
        "choose an account",
        "use another account",
    ),
}


class Site(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str
    group: Literal["social", "media", "publishing", "work", "commerce"]
    url: str
    workflow: str
    sign_in_hosts: tuple[str, ...] = ()


def site_signals(inventory: Inventory) -> dict[str, list[dict[str, str]]]:
    result: dict[str, list[dict[str, str]]] = {}
    for label, words in SIGNALS.items():
        matches = []
        for item in inventory.elements:
            named = any(word in item.name.lower() for word in words)
            if label == "credential_field":
                named = named and "fill" in item.capabilities
            if label == "upload" and "upload" in item.capabilities:
                named = True
            if named:
                matches.append({"uia_id": item.uia_id, "role": item.role, "name": item.name})
        if matches:
            result[label] = matches
    file_inputs = [
        {"uia_id": item.uia_id, "role": item.role, "name": item.name}
        for item in inventory.elements
        if "upload" in item.capabilities
    ]
    if file_inputs:
        result["file_input"] = file_inputs
    return result


def is_sign_in_url(url: str, site: Site) -> bool:
    sign_in_paths = {"login", "signin", "log-in", "sign-in", "log_in", "sign_in"}
    location = urlsplit(url)
    return location.hostname in (
        "accounts.google.com",
        "login.live.com",
        "login.microsoftonline.com",
        *site.sign_in_hosts,
    ) or any(part.lower() in sign_in_paths for part in location.path.split("/"))


async def inspect_site(uia: UIA, site: Site, output: Path, settle_ms: int) -> dict[str, object]:
    directory = output / site.id
    directory.mkdir(parents=True, exist_ok=True)
    observed: dict[str, object] = {
        "captured_at_utc": timestamp(),
        "requested_url": site.url,
        "candidate_workflow": site.workflow,
        "mode": "anonymous entry-page discovery",
        "status": "navigation_error",
        "access": "navigation_error",
        "http_status": None,
        "controls": 0,
    }
    try:
        async with uia.session() as session:
            page = await session.new_page()
            navigation = await page.navigate(site.url)
            observed["http_status"] = navigation.status
            observed["observed_url"] = public_url(navigation.url)
            observed["access"] = navigation.outcome
            observed["navigation"] = navigation.model_dump(exclude={"url"})
            if navigation.outcome == "challenge":
                observed["status"] = "challenge"
            elif navigation.status is not None and navigation.status >= 400:
                observed["status"] = "http_error"
            else:
                observed["status"] = "scan_error"
                await asyncio.sleep(settle_ms / 1000)

            if navigation.outcome == "loaded" and is_sign_in_url(page.url, site):
                observed["access"] = "sign_in_page"
            try:
                inventory = await page.scan(fresh=True)
            except UIAError as error:
                if navigation.outcome != "loaded" or error.code != ErrorCode.SCAN_FAILED:
                    raise
                observed["initial_scan_error"] = error.code
                await asyncio.sleep(0.35)
                inventory = await page.scan(fresh=True)
            observed["observed_url"] = public_url(page.url)
            if navigation.outcome == "loaded" and is_sign_in_url(page.url, site):
                observed["access"] = "sign_in_page"
            observed["inventory"] = write_inventory(directory, "before", inventory, page.url)
            observed["controls"] = len(inventory.elements)
            observed["signals"] = site_signals(inventory)
            if observed["status"] == "scan_error":
                observed["status"] = "scanned" if inventory.elements else "empty_inventory"
    except UIAError as error:
        observed["error_code"] = error.code
        observed["detail"] = str(error)
        cause = re.search(r"net::ERR_[A-Z0-9_]+", str(error.__cause__))
        if cause is not None:
            observed["network_error"] = cause.group()
    except Error:
        observed["error_code"] = "BROWSER_ERROR"

    write_json(directory / "report.json", observed)
    return {
        "id": site.id,
        "name": site.name,
        "group": site.group,
        "requested_url": site.url,
        "observed_url": observed.get("observed_url"),
        "status": observed["status"],
        "access": observed["access"],
        "network_error": observed.get("network_error"),
        "http_status": observed["http_status"],
        "controls": observed["controls"],
        "signals": sorted(observed.get("signals", {})),
        "report": f"{site.id}/report.json",
    }


async def scan(sites: list[Site], output: Path, concurrency: int, settle_ms: int) -> None:
    browser_slots = asyncio.Semaphore(concurrency)
    finished = 0
    started = timestamp()
    async with UIA(timeout_ms=15_000) as uia:

        async def inspect(site: Site) -> dict[str, object]:
            nonlocal finished
            async with browser_slots:
                result = await inspect_site(uia, site, output, settle_ms)
                finished += 1
                print(
                    f"{finished}/{len(sites)} {site.name}: {result['status']} "
                    f"({result['controls']} controls)",
                    flush=True,
                )
                return result

        results = await asyncio.gather(*(inspect(site) for site in sites))
        report = {
            "schema_version": 1,
            "started_at_utc": started,
            "finished_at_utc": timestamp(),
            "python_uia": version("python-uia"),
            "playwright": version("playwright"),
            "chromium": uia.browser_version,
            "mode": "headless, one fresh anonymous context per entry page",
            "settle_ms": settle_ms,
            "summary": dict(Counter(item["status"] for item in results)),
            "access_summary": dict(Counter(item["access"] for item in results)),
            "sites": results,
        }
    write_json(output / "index.json", report)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default=CATALOG, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--site", action="append")
    parser.add_argument("--concurrency", default=5, type=int, choices=range(1, 9), metavar="1-8")
    parser.add_argument("--settle-ms", type=int, default=450)
    parser.add_argument(
        "--recheck", type=Path, help="Select empty inventories and scan errors from this index."
    )
    args = parser.parse_args()
    sites = TypeAdapter(list[Site]).validate_json(args.catalog.read_bytes())
    if args.site is not None and set(args.site) - {site.id for site in sites}:
        parser.error("All selected site IDs must be defined in the catalog.")
    if len({site.id for site in sites}) != len(sites):
        parser.error("Catalog site IDs must be unique.")
    selected = [site for site in sites if args.site is None or site.id in args.site]
    if not 0 <= args.settle_ms <= 10_000:
        parser.error("Settle time must be between 0 and 10000 milliseconds.")
    if args.recheck is not None:
        previous = json.loads(args.recheck.read_text(encoding="utf-8"))
        retry_sites = {
            site["id"]
            for site in previous["sites"]
            if site["status"] in ("empty_inventory", "scan_error")
        }
        selected = [site for site in selected if site.id in retry_sites]
    args.output.mkdir(parents=True, exist_ok=True)
    asyncio.run(scan(selected, args.output, args.concurrency, args.settle_ms))


if __name__ == "__main__":
    main()
