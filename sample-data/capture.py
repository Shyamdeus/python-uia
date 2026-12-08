"""Capture public-site inventories and replay read-only Python UIA examples."""

import argparse
import asyncio
import json
from collections import Counter
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, TypeAdapter, model_validator

from python_uia import UIA, ErrorCode, Expectation, Inventory, UIAError, UIAPage

SAMPLE_DATA = Path(__file__).resolve().parent
VERSION = 1


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str
    name: str | None = None
    scope: str | None = None
    in_viewport: bool | None = None


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    operation: Literal["find", "click", "fill", "select", "press", "probe_file_chooser"]
    target: Target
    value: str | None = None
    expect: Expectation | None = None
    expected_error: ErrorCode | None = None

    @model_validator(mode="after")
    def validate_step(self) -> "Step":
        takes_value = self.operation in ("fill", "select", "press")
        if takes_value != (self.value is not None):
            raise ValueError("Supply a value only for fill, select, or press.")
        if self.operation in ("click", "press") and self.expect is None:
            raise ValueError("Provide a verification condition for click and press.")
        if self.expected_error is not None and self.operation != "find":
            raise ValueError("Expected errors describe lookup probes only.")
        return self


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    url: str
    ready: Expectation | None = None
    coverage: str
    steps: list[Step]


def timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def public_url(url: str) -> str:
    parsed = urlsplit(url)
    return parsed._replace(netloc=parsed.netloc.rsplit("@", 1)[-1], query="", fragment="").geturl()


def write_json(path: Path, result: object) -> None:
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_inventory(
    directory: Path, label: Literal["before", "after"], inventory: Inventory, url: str
) -> dict[str, object]:
    path = directory / f"{label}.jsonl"
    with path.open("w", encoding="utf-8", newline="\n") as file:
        for item in inventory.elements:
            file.write(item.model_dump_json(exclude={"profile_id", "page_id", "session_id"}) + "\n")

    return {
        "url": public_url(url),
        "inventory": path.name,
        "page_id": inventory.page_id,
        "session_id": inventory.session_id,
        "revision": inventory.revision,
        "controls": len(inventory.elements),
        "in_viewport": sum(item.in_viewport for item in inventory.elements),
        "visually_transparent": sum(not item.visually_rendered for item in inventory.elements),
        "role_counts": dict(sorted(Counter(item.role for item in inventory.elements).items())),
        "skipped_frames": inventory.skipped_frames,
    }


async def run_step(page: UIAPage, step: Step) -> dict[str, object]:
    record: dict[str, object] = {
        "id": step.id,
        "operation": step.operation,
        "target": step.target.model_dump(exclude_none=True),
    }
    if step.expected_error is not None:
        record["expected_error"] = step.expected_error
    try:
        element = await page.find(**step.target.model_dump())
    except UIAError as error:
        return {
            **record,
            "outcome": "lookup_error",
            "passed": error.code == step.expected_error,
            "error_code": error.code,
        }

    record["element"] = element.model_dump(mode="json", exclude={"profile_id"})
    if step.operation == "find":
        return {**record, "outcome": "found", "passed": step.expected_error is None}

    if step.operation == "click":
        result = await page.click(element.uia_id, expect=step.expect)
    elif step.operation == "probe_file_chooser":
        result = await page.probe_file_chooser(element.uia_id, expect=step.expect)
    else:
        assert step.value is not None
        operation = {"fill": page.fill, "select": page.select, "press": page.press}[step.operation]
        result = await operation(element.uia_id, step.value, expect=step.expect)
    return {
        **record,
        "outcome": result.status,
        "passed": result.verified,
        "result": result.model_dump(mode="json"),
        "observed_url": public_url(page.url),
    }


async def capture_site(uia: UIA, case: Case, output: Path) -> dict[str, object]:
    directory = output / case.id
    directory.mkdir(parents=True, exist_ok=True)
    steps: list[dict[str, object]] = []
    report: dict[str, object] = {
        "schema_version": VERSION,
        "site": case.name,
        "requested_url": case.url,
        "captured_at_utc": timestamp(),
        "coverage": case.coverage,
        "steps": steps,
        "passed": False,
    }
    async with uia.session() as session:
        page = await session.new_page()
        try:
            navigation = await page.navigate(case.url)
            status = navigation.status
            report["initial_http_status"] = status
            report["navigation"] = navigation.model_dump(exclude={"url"})
            initial = None
            try:
                initial = await page.scan(fresh=True)
                report["controls_at_dom_content_loaded"] = len(initial.elements)
            except UIAError as error:
                if case.ready is None or error.code != ErrorCode.SCAN_FAILED:
                    raise
                report["initial_scan_error"] = error.code
            if navigation.outcome != "loaded":
                if initial is not None:
                    report["before"] = write_inventory(directory, "before", initial, page.url)
                report["stopped"] = f"Initial navigation outcome: {navigation.outcome}."
            else:
                if case.ready is not None:
                    await page.wait_for(case.ready)
                before = await page.scan(fresh=True)
                report["before"] = write_inventory(directory, "before", before, page.url)
                for step in case.steps:
                    observed = await run_step(page, step)
                    steps.append(observed)
                    if not observed["passed"]:
                        report["stopped"] = f"Unexpected outcome for {step.id}."
                        break
                after = await page.scan(fresh=True)
                report["after"] = write_inventory(directory, "after", after, page.url)
                report["passed"] = len(steps) == len(case.steps) and all(
                    item["passed"] for item in steps
                )
        except UIAError as error:
            report["error_code"] = error.code
            report["stopped"] = str(error)
            if "before" not in report:
                try:
                    report["before"] = write_inventory(
                        directory, "before", await page.scan(fresh=True), page.url
                    )
                except UIAError:
                    pass
    write_json(directory / "report.json", report)
    print(f"{case.name}: {'passed' if report['passed'] else 'review'}", flush=True)
    return {
        "site_id": case.id,
        "site": case.name,
        "passed": report["passed"],
        "verified_actions": sum(item["outcome"] == "verified" for item in steps),
        "expected_lookup_errors": sum(
            item["outcome"] == "lookup_error" and item["passed"] is True for item in steps
        ),
        "report": f"{case.id}/report.json",
    }


async def capture(cases: list[Case], output: Path) -> bool:
    async with UIA(timeout_ms=15_000) as uia:
        batch = {
            "schema_version": VERSION,
            "captured_at_utc": timestamp(),
            "python_uia": version("python-uia"),
            "playwright": version("playwright"),
            "chromium": uia.browser_version,
            "mode": "headless, fresh anonymous session per site",
            "sites": [await capture_site(uia, case, output) for case in cases],
        }
    write_json(output / "index.json", batch)
    return all(site["passed"] for site in batch["sites"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=SAMPLE_DATA / "cases.json")
    parser.add_argument(
        "--output", required=True, type=Path, help="Directory for generated reports."
    )
    parser.add_argument("--site", action="append")
    args = parser.parse_args()
    cases = TypeAdapter(list[Case]).validate_json(args.cases.read_bytes())
    if args.site is not None and set(args.site) - {case.id for case in cases}:
        parser.error("All selected site IDs must be defined in the case file.")
    selected = [case for case in cases if args.site is None or case.id in args.site]
    args.output.mkdir(parents=True, exist_ok=True)
    return 0 if asyncio.run(capture(selected, args.output)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
