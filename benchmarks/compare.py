import argparse
import asyncio
import json
import math
import platform
import random
import statistics
from collections.abc import Awaitable, Callable
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import psutil
from playwright.async_api import Page, async_playwright, expect

from python_uia import UIA, Expectation, UIAPage
from tests.site import serve

ROOT = Path(__file__).resolve().parents[1]

MODES = {
    "bundled-headless": (True, None),
    "bundled-headed": (False, None),
    "chrome-headless": (True, "chrome"),
    "chrome-headed": (False, "chrome"),
}
EXPECTED = {"Email address", "Priority", "Subscribe", "Save"}
ADD_CONTROL = """() => {
    const button = document.createElement("button");
    button.textContent = "New control";
    document.body.append(button);
}"""
NATIVE_PROBE = """() => Array.from(document.querySelectorAll('button, input, select, textarea, a[href]'))
    .filter(el => !el.matches(':disabled') && el.checkVisibility())
    .map(el => Array.from(el.labels || [], label => label.textContent).join(' ').trim()
                || el.getAttribute('aria-label') || el.textContent.trim())"""


def elapsed(start: float) -> float:
    return (perf_counter() - start) * 1_000


async def uia_sample(page: UIAPage, url: str) -> dict[str, float | int]:
    started = perf_counter()
    await page.goto(url)
    navigation_ms = elapsed(started)
    started = perf_counter()
    inventory = await page.scan(fresh=True)
    discovery_ms = elapsed(started)
    named = {element.name: element.uia_id for element in inventory.elements}
    row: dict[str, float | int] = {
        "navigation_ms": navigation_ms,
        "discovery_ms": discovery_ms,
        "true_positives": len(named.keys() & EXPECTED),
        "false_positives": len(named.keys() - EXPECTED),
        "false_negatives": len(EXPECTED - named.keys()),
    }

    started = perf_counter()
    results = [
        await page.fill(named["Email address"], "benchmark@example.invalid"),
        await page.select(named["Priority"], "urgent"),
        await page.check(named["Subscribe"]),
        await page.click(named["Save"], expect=Expectation(visible_text="Saved")),
    ]
    row["workflow_ms"] = elapsed(started)
    row["verified_actions"] = sum(result.verified for result in results)
    started = perf_counter()
    await page._page.evaluate(ADD_CONTROL)
    await page.scan()
    row["update_ms"] = elapsed(started)
    return row


async def raw_sample(page: Page, url: str, *, discover: bool) -> dict[str, float | int]:
    started = perf_counter()
    await page.goto(url, wait_until="domcontentloaded")
    row: dict[str, float | int] = {"navigation_ms": elapsed(started)}
    if discover:
        started = perf_counter()
        names = set(await page.evaluate(NATIVE_PROBE))
        row["discovery_ms"] = elapsed(started)
        row["true_positives"] = len(names & EXPECTED)
        row["false_positives"] = len(names - EXPECTED)
        row["false_negatives"] = len(EXPECTED - names)

    started = perf_counter()
    field = page.locator("#email")
    await field.fill("benchmark@example.invalid")
    await expect(field).to_have_value("benchmark@example.invalid")
    priority = page.locator("#priority")
    await priority.select_option("urgent")
    await expect(priority).to_have_value("urgent")
    checkbox = page.locator("#subscribe")
    await checkbox.check()
    await expect(checkbox).to_be_checked()
    await page.locator("#save").click()
    await expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    row["workflow_ms"] = elapsed(started)
    row["verified_actions"] = 4
    if discover:
        started = perf_counter()
        await page.evaluate(ADD_CONTROL)
        await page.evaluate(NATIVE_PROBE)
        row["update_ms"] = elapsed(started)
    return row


def memory() -> dict[str, float]:
    parent = psutil.Process()
    children_rss = 0
    for child in parent.children(recursive=True):
        try:
            if any(
                part in child.name().lower() for part in ("chrome", "chromium", "headless_shell")
            ):
                children_rss += child.memory_info().rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return {
        "python_rss_mib": round(parent.memory_info().rss / 1024**2, 2),
        "browser_rss_mib": round(children_rss / 1024**2, 2),
    }


async def measure(
    label: str,
    browser_version: str,
    sample: Callable[[], Awaitable[dict[str, float | int]]],
    count: int,
    warmup: int,
) -> dict[str, object]:
    for _ in range(warmup):
        await sample()
    rows = [await sample() for _ in range(count)]
    measurements = {}
    for key in rows[0]:
        if key.endswith("_ms"):
            values = sorted(row[key] for row in rows)
            measurements[key] = {
                "median": round(statistics.median(values), 2),
                "p95": round(values[math.ceil(len(values) * 0.95) - 1], 2),
            }
    memory_snapshot = memory()
    return {
        "label": label,
        "browser_version": browser_version,
        "measurements": measurements,
        "memory_snapshot": memory_snapshot,
        "verified_actions": sum(row["verified_actions"] for row in rows),
        "expected_actions": count * 4,
        "samples": rows,
    }


async def compare(url: str, modes: list[str], samples: int, warmup: int) -> list[dict[str, object]]:
    variants = [
        (mode, implementation)
        for mode in modes
        for implementation in ("python-uia", "playwright-explicit", "playwright-native-probe")
    ]
    random.Random(125).shuffle(variants)
    output = []
    for mode, implementation in variants:
        headless, channel = MODES[mode]
        label = f"{mode}/{implementation}"
        if implementation == "python-uia":
            async with UIA(headless=headless, channel=channel) as uia, uia.session() as session:
                uia_page = await session.new_page()
                result = await measure(
                    label, uia.browser_version, lambda: uia_sample(uia_page, url), samples, warmup
                )
        else:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=headless, channel=channel)
                context = await browser.new_context()
                raw_page = await context.new_page()
                try:

                    async def probe() -> dict[str, float | int]:
                        return await raw_sample(
                            raw_page, url, discover=implementation.endswith("probe")
                        )

                    result = await measure(label, browser.version, probe, samples, warmup)
                finally:
                    await context.close()
                    await browser.close()
        output.append(result)
        print(
            f"{label}: {result['verified_actions']}/{result['expected_actions']} verified",
            flush=True,
        )
    return sorted(output, key=lambda item: str(item["label"]))


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Python UIA against raw Playwright.")
    parser.add_argument("--mode", action="append", choices=MODES)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/results.local.json"))
    args = parser.parse_args()
    if args.samples < 1 or args.warmup < 0:
        parser.error("Use at least one sample and a nonnegative warmup count.")

    with serve(ROOT / "tests" / "fixtures") as base:
        results = asyncio.run(
            compare(
                base + "/benchmark.html",
                args.mode or ["bundled-headless"],
                args.samples,
                args.warmup,
            )
        )
    report = {
        "python": platform.python_version(),
        "os": platform.system(),
        "os_release": platform.release(),
        "playwright": version("playwright"),
        "dom_nodes": 5000,
        "samples_per_variant": args.samples,
        "warmup_per_variant": args.warmup,
        "results": results,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
