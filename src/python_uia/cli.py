import argparse
import asyncio
import os
import sys
from importlib.metadata import version

from playwright.async_api import Error

from . import UIA, Expectation, FilterPolicy, UIAError


async def _scan(args: argparse.Namespace) -> None:
    filter_policy = FilterPolicy(mode="balanced", blocked_hosts=tuple(args.block_host))
    async with (
        UIA(
            headless=not args.headed,
            timeout_ms=args.timeout_ms,
            filtering=filter_policy if args.block_host else None,
        ) as uia,
        uia.session() as session,
    ):
        page = await session.new_page()
        await page.goto(args.url)
        if args.wait_for_text:
            await page.wait_for(Expectation(visible_text=args.wait_for_text))
        inventory = await page.scan(fresh=True)
        print(inventory.model_dump_json(indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python-uia")
    parser.add_argument("--version", action="version", version=version("python-uia"))
    subcommands = parser.add_subparsers(dest="command", required=True)
    scanner = subcommands.add_parser("scan", help="Print an actionable element inventory as JSON.")
    scanner.add_argument("url")
    scanner.add_argument("--headed", action="store_true")
    scanner.add_argument("--wait-for-text", help="Wait for exact visible text before scanning.")
    scanner.add_argument("--timeout-ms", type=int, default=10_000)
    scanner.add_argument("--block-host", action="append", default=[])

    server = subcommands.add_parser("serve", help="Run the authenticated API on localhost.")
    server.add_argument("--port", type=int, default=8765)
    server.add_argument("--headed", action="store_true")
    server.add_argument("--profiles-dir")

    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            asyncio.run(_scan(args))
        else:
            try:
                import uvicorn

                from .api import create_app
            except ImportError:
                parser.error("Install the api extra before running serve.")
            token = os.environ.get("PYTHON_UIA_TOKEN", "")
            if not 1 <= args.port <= 65535:
                parser.error("--port must be between 1 and 65535.")
            uia = UIA(headless=not args.headed, profiles_dir=args.profiles_dir)
            uvicorn.run(
                create_app(uia, token=token), host="127.0.0.1", port=args.port, access_log=False
            )
    except UIAError as exc:
        print(f"{exc.code}: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"Invalid argument: {exc}", file=sys.stderr)
        return 1
    except Error:
        print(
            "Could not start Chromium. Run python -m playwright install chromium.", file=sys.stderr
        )
        return 1
    return 0
