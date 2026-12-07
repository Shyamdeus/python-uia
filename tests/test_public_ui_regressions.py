import asyncio

import pytest
from playwright.async_api import Route

from python_uia import UIA, ErrorCode, Expectation, UIAError, VisibleControl


async def test_names_follow_rendered_labels_and_explicit_hidden_references(
    uia: UIA, site: str
) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        assert await page.goto(site + "/responsive-controls.html") == 200

        assert (await page.find(role="button", name="JavaScript")).visually_rendered
        assert (await page.find(role="button", name="Search the site")).visually_rendered
        assert (await page.find(role="button", name="Accessible label")).visually_rendered

        await page._page.set_viewport_size({"height": 720, "width": 400})
        assert (await page.find(role="button", name="JS")).visually_rendered
        with pytest.raises(UIAError) as missing:
            await page.find(role="button", name="JavaScript")
        assert missing.value.code == ErrorCode.ELEMENT_NOT_FOUND


async def test_viewport_filter_disambiguates_duplicate_controls(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site + "/responsive-controls.html")
        with pytest.raises(UIAError) as ambiguous:
            await page.find(role="searchbox", name="Quick search")
        assert ambiguous.value.code == ErrorCode.AMBIGUOUS_ELEMENT

        visible = await page.find(role="searchbox", name="Quick search", in_viewport=True)
        offscreen = await page.find(role="searchbox", name="Quick search", in_viewport=False)
        assert visible.in_viewport and not offscreen.in_viewport
        assert visible.uia_id != offscreen.uia_id
        assert (await page.fill(visible.uia_id, "asyncio")).verified


async def test_transparent_select_must_receive_pointer_hits(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site + "/responsive-controls.html")
        choice = await page.find(role="combobox", name="Search language")
        assert choice.in_viewport and choice.hit_testable
        assert not choice.visually_rendered
        assert (await page.select(choice.uia_id, "es")).verified

        with pytest.raises(UIAError) as missing:
            await page.find(role="combobox", name="Masked language")
        assert missing.value.code == ErrorCode.ELEMENT_NOT_FOUND


async def test_verify_a_control_by_accessible_name(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site + "/responsive-controls.html")
        button = await page.find(role="button", name="Open menu")
        result = await page.click(
            button.uia_id,
            expect=Expectation(
                visible_control=VisibleControl(role="link", name="See all JavaScript references")
            ),
        )
        assert result.verified
        assert result.evidence == ("visible_control",)


async def test_verified_url_waits_for_the_new_document(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site + "/responsive-controls.html")
        link = await page.find(role="link", name="Open delayed page")
        browser_requested_script = asyncio.Event()
        release_script = asyncio.Event()

        async def delayed_script(route: Route) -> None:
            browser_requested_script.set()
            await release_script.wait()
            await route.fulfill(content_type="text/javascript", body="")

        await page._page.route("**/navigation-check.js", delayed_script)
        destination = site + "/navigation-check.html"
        click = asyncio.create_task(page.click(link.uia_id, expect=Expectation(url=destination)))
        try:
            await asyncio.wait_for(browser_requested_script.wait(), 3)
            assert page.url == destination
            await asyncio.sleep(0.1)
            assert not click.done()
        finally:
            release_script.set()
        assert (await click).verified
        assert (
            await page.find(role="button", name="New document control")
        ).name == "New document control"
