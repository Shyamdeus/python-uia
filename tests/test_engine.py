import asyncio
from urllib.parse import urlsplit, urlunsplit

import pytest

from python_uia import UIA, Capability, ErrorCode, Expectation, FilterPolicy, UIAError


async def test_discover_and_verify_native_actions(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site)
        inventory = await page.scan()
        names = {item.name for item in inventory.elements}
        assert {"Email address", "Password", "Priority", "Subscribe", "Shadow action"} <= names
        assert names.isdisjoint(
            {
                "Hidden control",
                "Disabled control",
                "Disabled descendant",
                "Inert control",
                "Hidden by details",
            }
        )
        assert len(inventory.elements) >= 20
        assert "secret-" not in inventory.model_dump_json()
        assert inventory == await page.scan()
        assert Capability.FILL not in (await page.find(name="Read only")).capabilities

        email = await page.find(role="textbox", name="Email address")
        assert (await page.fill(email.uia_id, "fixture@example.invalid")).verified
        priority = await page.find(role="combobox", name="Priority")
        assert (await page.select(priority.uia_id, "urgent")).verified
        subscribe = await page.find(role="checkbox", name="Subscribe")
        assert (await page.check(subscribe.uia_id)).verified
        assert (await page.check(subscribe.uia_id, False)).verified
        details = await page.find(role="button", name="Open details")
        assert (
            await page.press(
                details.uia_id, "Enter", expect=Expectation(visible_text="Details opened")
            )
        ).verified
        editor = await page.find(role="textbox", name="Editable note")
        assert (await page.fill(editor.uia_id, "A new note")).verified

        unsupported = await page.select(email.uia_id, "normal")
        assert unsupported.error_code == ErrorCode.UNSUPPORTED_ACTION


async def test_rerender_ambiguity_and_scope(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site)
        before = await page.find(role="button", name="Save preferences")
        replace = await page.find(name="Replace save button")
        assert (await page.click(replace.uia_id)).status == "executed"
        assert (
            await page.click(before.uia_id, expect=Expectation(visible_text="Saved 1"))
        ).verified

        with pytest.raises(UIAError, match="Several controls") as error:
            await page.find(role="button", name="Edit")
        assert error.value.code == ErrorCode.AMBIGUOUS_ELEMENT
        row = await page.find(role="button", name="Edit", scope="beta")
        assert (
            await page.click(row.uia_id, expect=Expectation(visible_text="Editing beta"))
        ).verified

        duplicate = await page.find(name="Duplicate save button")
        await page.click(duplicate.uia_id)
        result = await page.click(before.uia_id)
        assert (result.status, result.error_code) == ("failed", ErrorCode.AMBIGUOUS_ELEMENT)
        await page.wait_for(Expectation(visible_text="Saved 1"))


async def test_split_stable_keys_do_not_guess(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site)
        await page._page.locator('[data-testid="save"]').evaluate("(el) => { el.id = 'save-id'; }")
        original = await page.find(name="Save preferences")
        await page._page.locator("#save-id").evaluate(
            """(el) => {
                const first = el.cloneNode(true);
                const second = el.cloneNode(true);
                first.removeAttribute('id');
                second.removeAttribute('data-testid');
                el.replaceWith(first, second);
            }"""
        )
        result = await page.click(original.uia_id)
        assert result.status == "failed"
        assert result.error_code in (ErrorCode.STALE_ELEMENT, ErrorCode.AMBIGUOUS_ELEMENT)


async def test_navigation_and_session_scope(uia: UIA, site: str) -> None:
    async with uia.session() as first, uia.session() as second:
        p1, p2 = await asyncio.gather(first.new_page(), second.new_page())
        await asyncio.gather(p1.goto(site), p2.goto(site))
        original = await p1.find(name="Save preferences")
        cross = await p2.click(original.uia_id)
        assert cross.error_code == ErrorCode.STALE_ELEMENT
        await p1.goto(site + "/frame.html")
        await p1.goto(site)
        assert (await p1.click(original.uia_id)).error_code == ErrorCode.STALE_ELEMENT
        assert (await p1.find(name="Save preferences")).uia_id != original.uia_id


async def test_shadow_and_nested_cross_origin_frames(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site)
        shadow = await page.find(name="Shadow action")
        assert (
            await page.click(shadow.uia_id, expect=Expectation(visible_text="Shadow action done"))
        ).verified
        url = urlsplit(site)
        cross_origin = urlunsplit((url.scheme, f"localhost:{url.port}", "/frame.html", "", ""))
        async with page._page.expect_event(
            "framenavigated", predicate=lambda frame: frame.url == cross_origin
        ):
            await page._page.evaluate(
                """(url) => {
                    const iframe = document.createElement('iframe');
                    iframe.srcdoc = '<iframe src="' + url + '"></iframe>';
                    document.body.append(iframe);
                }""",
                cross_origin,
            )
        await page.wait_for(Expectation(visible_text="Confirm frame"))
        control = await page.find(role="button", name="Confirm frame")
        assert control.frame_id != shadow.frame_id
        assert (
            await page.click(control.uia_id, expect=Expectation(visible_text="Frame confirmed"))
        ).verified
        await page._page.locator("iframe").evaluate("(el) => el.remove()")
        assert (await page.click(control.uia_id)).error_code == ErrorCode.STALE_ELEMENT


async def test_incremental_inventory_events(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site)
        events = page.changes(interval=0.01)
        first = await anext(events)
        await page._page.evaluate(
            """() => {
                const b = document.createElement('button');
                b.textContent = 'New control';
                document.body.append(b);
            }"""
        )
        second = await asyncio.wait_for(anext(events), 2)
        await events.aclose()
        assert second.revision > first.revision
        assert [element.name for element in second.added] == ["New control"]


async def test_verification_timeout_does_not_repeat(site: str) -> None:
    async with UIA(timeout_ms=900) as uia, uia.session() as session:
        page = await session.new_page()
        await page.goto(site)
        button = await page.find(name="Save preferences")
        result = await page.click(
            button.uia_id, expect=Expectation(visible_text="Wrong confirmation")
        )
        assert (result.status, result.error_code) == ("unverified", ErrorCode.VERIFICATION_FAILED)
        await page.wait_for(Expectation(visible_text="Saved 1"))


@pytest.mark.parametrize(
    ("policy", "tracker"),
    [
        (FilterPolicy(), "loaded"),
        (FilterPolicy(mode="balanced", blocked_hosts=("localhost",)), "blocked"),
        (FilterPolicy(mode="strict"), "blocked"),
        (FilterPolicy(mode="strict", allowed_hosts=("localhost",)), "loaded"),
    ],
)
async def test_filtering_preserves_first_party(
    site: str, policy: FilterPolicy, tracker: str
) -> None:
    async with UIA(filtering=policy, timeout_ms=5_000) as uia, uia.session() as session:
        page = await session.new_page()
        await page.goto(site + "/filter.html")
        await page.wait_for(Expectation(visible_text="Essential request loaded"))
        await page.wait_for(Expectation(visible_text=f"Tracker request {tracker}"))
        if tracker == "loaded":
            await page.wait_for(Expectation(visible_text="Confirm frame"))
        else:
            assert all(
                item.name != "Confirm frame" for item in (await page.scan(fresh=True)).elements
            )
