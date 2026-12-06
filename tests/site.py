from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


class FrameworkHandler(QuietHandler):
    def translate_path(self, path: str) -> str:
        translated = Path(super().translate_path(path))
        if not translated.exists() and not translated.suffix:
            return str(Path(self.directory) / "index.html")
        return str(translated)


@contextmanager
def serve(directory: Path, *, spa: bool = False) -> Iterator[str]:
    handler_type = FrameworkHandler if spa else QuietHandler
    handler = partial(handler_type, directory=str(directory))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()
