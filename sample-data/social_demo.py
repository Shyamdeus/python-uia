"""Verify login and media draft workflows on a loopback-only demo site."""

import argparse
import asyncio
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from zlib import compress, crc32

from capture import timestamp, write_json

from python_uia import UIA, ActionResult, Expectation

LOGIN = """
<h1>Creator demo sign-in</h1>
<form method="post" action="/login">
    <label>Email <input type="email" name="email" required></label>
    <label>Password <input type="password" name="password" required></label>
    <button>Sign in</button>
</form>
"""
STUDIO = """
<h1>Creator demo dashboard</h1>
<a href="/compose/post">Create photo post</a>
<a href="/compose/story">Create story</a>
"""
DRAFT_NAMES = {"post": "Photo post", "story": "Story"}
SIGNATURE = b"\x89PNG\r\n\x1a\n"


def composer(kind: str) -> str:
    if kind == "post":
        attachment = (
            '<label>Upload photo <input id="media" type="file" name="photo" required></label>'
        )
    else:
        attachment = """
            <button type="button" id="picker">Add story photo</button>
            <input id="media" type="file" name="photo" hidden required>
            <script>
                document.getElementById("picker").onclick = () => document.getElementById("media").click();
            </script>
        """
    return f"""
        <h1>{DRAFT_NAMES[kind]} composer</h1>
        <form method="post" enctype="multipart/form-data" action="/draft/{kind}">
            <label>Caption <textarea name="caption" required></textarea></label>
            {attachment}
            <p role="status"></p>
            <button>Save draft</button>
        </form>
        <script>
            document.getElementById("media").onchange = () => {{
                document.querySelector('[role="status"]').textContent = "Image attached";
            }};
        </script>
    """


class CreatorDemo(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass

    def _html(self, body: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        payload = ('<!doctype html><html lang="en"><meta charset="utf-8">' + body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _signed_in(self) -> bool:
        return "demo_session=fixture" in self.headers.get("Cookie", "").split("; ")

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
            self._html(LOGIN)
        elif not self._signed_in():
            self._html("<h1>Sign in required</h1>", HTTPStatus.UNAUTHORIZED)
        elif path == "/studio":
            self._html(STUDIO)
        elif path.startswith("/compose/") and path.rsplit("/", 1)[-1] in DRAFT_NAMES:
            self._html(composer(path.rsplit("/", 1)[-1]))
        else:
            self._html("<h1>Unknown page</h1>", HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 1_048_576:
            self._html("<h1>Invalid submission</h1>", HTTPStatus.BAD_REQUEST)
            return
        body = self.rfile.read(length)
        if path == "/login":
            fields = parse_qs(body)
            if fields.get(b"email") != [b"creator@example.invalid"] or fields.get(b"password") != [
                b"local-demo-only"
            ]:
                self._html("<h1>Sign-in rejected</h1>", HTTPStatus.UNAUTHORIZED)
                return
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header(
                "Set-Cookie", "demo_session=fixture; Path=/; HttpOnly; SameSite=Strict"
            )
            self.send_header("Location", "/studio")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        kind = path.removeprefix("/draft/")
        if not self._signed_in() or kind not in DRAFT_NAMES:
            self._html("<h1>Sign in required</h1>", HTTPStatus.UNAUTHORIZED)
            return
        content_type = self.headers.get("Content-Type", "")
        request = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {content_type}\r\n\r\n".encode() + body
        )
        fields = {
            part.get_param("name", header="Content-Disposition"): part.get_payload(decode=True)
            for part in request.iter_parts()
        }
        photo = fields.get("photo")
        caption = fields.get("caption")
        if not isinstance(photo, bytes) or not photo.startswith(SIGNATURE) or not caption:
            self._html("<h1>Media or caption missing</h1>", HTTPStatus.BAD_REQUEST)
            return

        self._html(
            f"<h1>{DRAFT_NAMES[kind]} draft saved</h1>"
            f"<p>Server received {len(photo)} image bytes</p>"
            '<a href="/studio">Back to creator dashboard</a>'
        )


@contextmanager
def demo_site() -> Iterator[str]:
    with ThreadingHTTPServer(("127.0.0.1", 0), CreatorDemo) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


def test_image() -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        content = kind + payload
        return struct.pack(">I", len(payload)) + content + struct.pack(">I", crc32(content))

    header = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    line = b"\x00\x42\x85\xf4\x00\xcc\x99"
    return (
        SIGNATURE
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", compress(line * 2))
        + chunk(b"IEND", b"")
    )


async def replay(base: str, asset: Path) -> dict[str, object]:
    results: dict[str, dict[str, object]] = {}

    def record(name: str, result: ActionResult) -> None:
        result.require_verified()
        results[name] = {"status": result.status, "evidence": list(result.evidence)}

    async with UIA() as uia, uia.session() as session:
        page = await session.new_page()
        assert await page.goto(base) == 200
        email = await page.find(role="textbox", name="Email")
        record("fill_login_email", await page.fill(email.uia_id, "creator@example.invalid"))
        password = await page.find(role="textbox", name="Password")
        record("fill_login_password", await page.fill(password.uia_id, "local-demo-only"))
        sign_in = await page.find(role="button", name="Sign in")
        record(
            "login",
            await page.click(
                sign_in.uia_id,
                expect=Expectation(
                    url=f"{base}/studio",
                    visible_text="Creator demo dashboard",
                ),
            ),
        )

        for kind, link_name, upload_role, upload_name in (
            ("post", "Create photo post", "input", "Upload photo"),
            ("story", "Create story", "button", "Add story photo"),
        ):
            link = await page.find(role="link", name=link_name)
            record(
                f"open_{kind}_composer",
                await page.click(
                    link.uia_id,
                    expect=Expectation(
                        visible_text=f"{DRAFT_NAMES[kind]} composer",
                    ),
                ),
            )
            caption = await page.find(role="textbox", name="Caption")
            record(f"fill_{kind}_caption", await page.fill(caption.uia_id, "Python UIA demo"))
            upload = await page.find(role=upload_role, name=upload_name)
            record(
                f"attach_{kind}_media",
                await page.upload(
                    upload.uia_id, asset, expect=Expectation(visible_text="Image attached")
                ),
            )
            save = await page.find(role="button", name="Save draft")
            record(
                f"save_{kind}_draft",
                await page.click(
                    save.uia_id,
                    expect=Expectation(
                        visible_text=f"{DRAFT_NAMES[kind]} draft saved",
                    ),
                ),
            )
            expected_bytes = asset.stat().st_size
            await page.wait_for(
                Expectation(visible_text=f"Server received {expected_bytes} image bytes")
            )
            results[f"save_{kind}_draft"]["server_received_image_bytes"] = expected_bytes

            dashboard = await page.find(role="link", name="Back to creator dashboard")
            record(
                f"return_after_{kind}",
                await page.click(
                    dashboard.uia_id,
                    expect=Expectation(
                        visible_text="Creator demo dashboard",
                    ),
                ),
            )

        return {
            "captured_at_utc": timestamp(),
            "python_uia": version("python-uia"),
            "browser": uia.browser_version,
            "mode": "loopback demo with a synthetic account and generated PNG",
            "verified_actions": len(results),
            "steps": results,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="python-uia-social-demo-") as directory, demo_site() as base:
        asset = Path(directory) / "demo-photo.png"
        asset.write_bytes(test_image())
        report = asyncio.run(replay(base, asset))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.output, report)
    print(f"Verified {report['verified_actions']} actions on the local creator demo.")


if __name__ == "__main__":
    main()
