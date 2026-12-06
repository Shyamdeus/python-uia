from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

from python_uia import UIA

from .site import serve

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def site() -> Iterator[str]:
    with serve(ROOT / "tests" / "fixtures") as base:
        yield base


@pytest.fixture(scope="session")
def frameworks() -> Iterator[str]:
    dist = ROOT / "examples" / "frameworks" / "dist"
    if not (dist / "index.html").is_file():
        pytest.skip("Build the framework fixtures with npm ci and npm run build.")
    with serve(dist, spa=True) as base:
        yield base


@pytest.fixture
async def uia(tmp_path: Path) -> AsyncIterator[UIA]:
    async with UIA(timeout_ms=5_000, profiles_dir=tmp_path) as runtime:
        yield runtime
