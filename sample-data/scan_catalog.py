"""Collect one anonymous Python UIA inventory from each catalog entry."""

import argparse
import asyncio
import json
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from typing import Literal

from capture import public_url, timestamp, write_inventory, write_json
from playwright.async_api import Error
from pydantic import BaseModel, Field, TypeAdapter

from python_uia import UIA, Inventory, UIAError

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
}


class Site(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str
    group: Literal["social", "media", "publishing", "work", "commerce"]
    url: str
    workflow: str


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
    return result


async def inspect_site(uia: UIA, site: Site, output: Path, settle_ms: int) -> dict[str, object]:
    directory = output / site.id
    directory.mkdir(parents=True, exist_ok=True)
    observed: dict[str, object] = {
        "captured_at_utc": timestamp(),
        "requested_url": site.url,
        "candidate_workflow": site.workflow,
        "mode": "anonymous entry-page discovery",
        "status": "navigation_error",
        "http_status": None,
        "controls": 0,
    }
    try:
        async with uia.session() as session:
            page = await session.new_page()
            observed["http_status"] = status = await page.goto(site.url)
            observed["observed_url"] = public_url(page.url)
            observed["status"] = (
                "http_error" if status is not None and status >= 400 else "scan_error"
            )
            if observed["status"] != "http_error":
                await asyncio.sleep(settle_ms / 1000)
            inventory = await page.scan(fresh=True)
            observed["observed_url"] = public_url(page.url)
            observed["inventory"] = write_inventory(directory, "before", inventory, page.url)
            observed["controls"] = len(inventory.elements)
            observed["signals"] = site_signals(inventory)
            if observed["status"] != "http_error":
                observed["status"] = "scanned" if inventory.elements else "empty_inventory"
    except UIAError as error:
        observed["error_code"] = error.code
        observed["detail"] = str(error)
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
            "sites": results,
        }
    write_json(output / "index.json", report)


def main() -> None:
    sites = TypeAdapter(list[Site]).validate_json(CATALOG.read_bytes())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--site", action="append", choices=[site.id for site in sites])
    parser.add_argument("--concurrency", default=5, type=int, choices=range(1, 9), metavar="1-8")
    parser.add_argument("--settle-ms", type=int, default=450)
    parser.add_argument(
        "--recheck", type=Path, help="Select empty inventories and scan errors from this index."
    )
    args = parser.parse_args()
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
