import argparse
import asyncio
import json
import platform
from collections.abc import Awaitable, Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from playwright.async_api import async_playwright, expect

from python_uia import UIA, Expectation, Session
from tests.site import serve

from .compare import ROOT, memory


async def exercise(
    number: int,
    iterations: int,
    ordinal: int,
    fill: Callable[[str], Awaitable[None]],
    save: Callable[[str], Awaitable[None]],
    barrier: asyncio.Barrier,
) -> int:
    await barrier.wait()
    verified = 0
    for turn in range(iterations):
        marker = f"session-{number}-{ordinal}-{turn}"
        await fill(marker)
        verified += 1
        await save(marker)
        verified += 1
    return verified


async def uia_level(url: str, count: int, iterations: int, directory: Path) -> dict[str, object]:
    async with UIA(max_concurrency=count, profiles_dir=directory) as uia:
        profiles = [uia.create_profile(f"benchmark-{count}-{index}") for index in range(count)]
        ordinals = {profile.profile_id: i for i, profile in enumerate(profiles)}
        barrier = asyncio.Barrier(count)
        snapshots: list[dict[str, float]] = []

        async def workflow(session: Session) -> int:
            assert session.profile_id is not None
            page = await session.new_page()
            await page.goto(url)
            await page.wait_for(Expectation(visible_text="No marker"))
            field = await page.find(name="Account marker")
            button = await page.find(name="Save marker")

            async def fill(marker: str) -> None:
                (await page.fill(field.uia_id, marker)).require_verified()

            async def save(marker: str) -> None:
                result = await page.click(
                    button.uia_id, expect=Expectation(visible_text=f"Current: {marker}")
                )
                result.require_verified()

            verified = await exercise(
                count, iterations, ordinals[session.profile_id], fill, save, barrier
            )
            if ordinals[session.profile_id] == 0:
                snapshots.append(memory())
            return verified

        started = perf_counter()
        jobs = await asyncio.wait_for(
            uia.run_many(
                (profile.profile_id for profile in profiles), workflow, max_concurrency=count
            ),
            120,
        )
        duration = perf_counter() - started
        return {
            "implementation": "python-uia",
            "concurrency": count,
            "browser_version": uia.browser_version,
            "seconds": round(duration, 3),
            "jobs_per_minute": round(
                sum(job.status == "completed" for job in jobs) * 60 / duration, 1
            ),
            "session_budgets_met": sum(job.status == "completed" for job in jobs),
            "verified_actions": sum(job.value for job in jobs if isinstance(job.value, int)),
            "expected_actions": count * iterations * 2,
            "memory_snapshot": snapshots[0] if snapshots else None,
        }


async def raw_level(url: str, count: int, iterations: int) -> dict[str, object]:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        barrier = asyncio.Barrier(count)
        snapshots: list[dict[str, float]] = []

        async def workflow(ordinal: int) -> int:
            context = await browser.new_context()
            try:
                page = await context.new_page()
                await page.goto(url, wait_until="domcontentloaded")
                await expect(page.get_by_text("No marker", exact=True)).to_be_visible()
                field = page.locator("#account")
                button = page.get_by_role("button", name="Save marker")

                async def fill(marker: str) -> None:
                    await field.fill(marker)
                    await expect(field).to_have_value(marker)

                async def save(marker: str) -> None:
                    await button.click()
                    await expect(page.get_by_text(f"Current: {marker}", exact=True)).to_be_visible()

                verified = await exercise(count, iterations, ordinal, fill, save, barrier)
                if ordinal == 0:
                    snapshots.append(memory())
                return verified
            finally:
                await context.close()

        started = perf_counter()
        try:
            results = await asyncio.wait_for(
                asyncio.gather(*(workflow(i) for i in range(count))), 120
            )
            duration = perf_counter() - started
            return {
                "implementation": "playwright-explicit",
                "concurrency": count,
                "browser_version": browser.version,
                "seconds": round(duration, 3),
                "jobs_per_minute": round(count * 60 / duration, 1),
                "session_budgets_met": len(results),
                "verified_actions": sum(results),
                "expected_actions": count * iterations * 2,
                "memory_snapshot": snapshots[0],
            }
        finally:
            await browser.close()


async def compare(
    url: str, levels: list[int], iterations: int, directory: Path
) -> list[dict[str, object]]:
    results = []
    for level in levels:
        for result in (
            await uia_level(url, level, iterations, directory),
            await raw_level(url, level, iterations),
        ):
            results.append(result)
            print(
                f"{result['implementation']} with {level} accounts: "
                f"{result['verified_actions']}/{result['expected_actions']} verified",
                flush=True,
            )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare isolated session throughput on local fixtures."
    )
    parser.add_argument("--level", action="append", type=int, choices=(1, 3, 5, 10))
    parser.add_argument("--iterations", type=int, default=15)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/sessions.local.json"))
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error("Use a positive iteration count.")
    levels = list(dict.fromkeys(args.level or [1, 3, 5, 10]))
    with TemporaryDirectory(prefix="python-uia-benchmark-") as directory:
        with serve(ROOT / "tests" / "fixtures") as base:
            results = asyncio.run(
                compare(base + "/session.html", levels, args.iterations, Path(directory))
            )
    report = {
        "python": platform.python_version(),
        "os": platform.system(),
        "iterations_per_session": args.iterations,
        "results": results,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
