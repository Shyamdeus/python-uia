import asyncio
from contextlib import suppress
from pathlib import Path

import pytest

from python_uia import UIA, ErrorCode, Expectation, Session, UIAError


async def write_marker(session: Session, url: str, marker: str) -> str:
    page = await session.new_page()
    await page.goto(url + "/session.html")
    await page.wait_for(Expectation(visible_text="No marker"))
    field = await page.find(name="Account marker")
    button = await page.find(name="Save marker")
    (await page.fill(field.uia_id, marker)).require_verified()
    (
        await page.click(button.uia_id, expect=Expectation(visible_text=f"Current: {marker}"))
    ).require_verified()
    return button.uia_id


async def test_three_accounts_run_concurrently_with_failure_isolation(uia: UIA, site: str) -> None:
    profiles = [uia.create_profile(alias) for alias in ("first", "second", "third")]
    started: dict[str, str] = {}
    all_running = asyncio.Event()
    barrier = asyncio.Barrier(3)

    async def workflow(session: Session) -> str:
        assert session.profile_id is not None
        marker = session.profile_id[:8]
        await barrier.wait()
        started[session.profile_id] = await write_marker(session, site, marker)
        if len(started) == 3:
            all_running.set()
        await all_running.wait()
        if session.profile_id == profiles[1].profile_id:
            raise RuntimeError("A single fixture job failed.")
        return marker

    result = await asyncio.wait_for(
        uia.run_many((profile.profile_id for profile in profiles), workflow), 20
    )
    assert [job.status for job in result] == ["completed", "failed", "completed"]
    assert [job.value for job in result[::2]] == [
        profiles[0].profile_id[:8],
        profiles[2].profile_id[:8],
    ]
    assert len(set(started.values())) == 3
    assert not uia.list_sessions()


async def test_state_is_encrypted_and_restored_across_runtimes(
    tmp_path: Path, site: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import keyring

    keys: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(keyring, "get_password", lambda service, name: keys.get((service, name)))
    monkeypatch.setattr(
        keyring, "set_password", lambda service, name, key: keys.__setitem__((service, name), key)
    )
    async with UIA(profiles_dir=tmp_path) as first:
        profile = first.create_profile("training")
        async with first.session(profile.profile_id) as session:
            await write_marker(session, site, "save-test-marker")
            await first.save_session(session.session_id)
    path = tmp_path / f"{profile.profile_id}.state.enc"
    assert "save-test-marker" not in path.read_text()
    assert keys

    async with UIA(profiles_dir=tmp_path) as reopened:
        assert reopened.list_profiles() == (profile,)
        async with reopened.session(profile.profile_id) as session:
            page = await session.new_page()
            await page.goto(site + "/session.html")
            await page.wait_for(Expectation(visible_text="Current: save-test-marker"))
        path.write_bytes(b"corrupted encrypted state")
        with pytest.raises(UIAError) as exc:
            await reopened.open_session(profile.profile_id)
        assert exc.value.code == ErrorCode.STATE_UNAVAILABLE
        reopened.delete_profile(profile.profile_id)
        assert not reopened.list_profiles()


async def test_profile_lock_shared_by_runtimes(tmp_path: Path) -> None:
    async with UIA(profiles_dir=tmp_path) as first, UIA(profiles_dir=tmp_path) as second:
        profile = first.create_profile("exclusive")
        async with first.session(profile.profile_id):
            with pytest.raises(UIAError) as exc:
                await second.open_session(profile.profile_id)
            assert exc.value.code == ErrorCode.PROFILE_IN_USE
        async with second.session(profile.profile_id) as session:
            assert session.profile_id == profile.profile_id


async def test_cancel_job_releases_profile(uia: UIA) -> None:
    profile = uia.create_profile("cancel test")
    began = asyncio.Event()

    async def work(_: Session) -> None:
        began.set()
        await asyncio.Event().wait()

    job = uia.submit_job(profile.profile_id, work)
    await asyncio.wait_for(began.wait(), 5)
    assert uia.cancel_job(job.job_id)
    assert (await asyncio.wait_for(job.wait(), 5)).status == "cancelled"
    async with uia.session(profile.profile_id) as session:
        assert session.profile_id == profile.profile_id


async def test_cancelling_batch_closes_its_sessions(uia: UIA) -> None:
    profile = uia.create_profile("cancel batch")
    began = asyncio.Event()

    async def work(_: Session) -> None:
        began.set()
        await asyncio.Event().wait()

    batch = asyncio.create_task(uia.run_many([profile.profile_id], work))
    await asyncio.wait_for(began.wait(), 5)
    batch.cancel()
    with suppress(asyncio.CancelledError):
        await batch
    assert uia.list_sessions() == ()
