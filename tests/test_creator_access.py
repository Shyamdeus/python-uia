import pytest
from playwright.async_api import Route

from python_uia import UIA, ErrorCode, Expectation, UIAError, VisibleControl


@pytest.mark.parametrize(
    ("status", "headers", "outcome"),
    [
        (200, {"cf-mitigated": "challenge"}, "challenge"),
        (200, {}, "loaded"),
        (401, {}, "authentication_required"),
        (403, {"server": "cloudflare"}, "access_denied"),
        (429, {"retry-after": "60"}, "rate_limited"),
        (404, {}, "http_error"),
    ],
)
async def test_navigation_reports_observed_access_state(
    uia: UIA, site: str, status: int, headers: dict[str, str], outcome: str
) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        url = site + "/protected"

        async def reply(route: Route) -> None:
            await route.fulfill(status=status, headers=headers, body="<h1>Fixture</h1>")

        await page._page.route(url, reply)
        result = await page.navigate(url)
        assert (result.url, result.status, result.outcome) == (url, status, outcome)
        assert result.retry_after == headers.get("retry-after")
        assert await page.goto(url) == status


async def test_account_switch_checks_the_exact_destination(uia: UIA, site: str) -> None:
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site + "/channel-switch.html")
        await page.wait_for(Expectation(visible_text="Active channel @demo-tech"))

        menu = await page.find(role="button", name="Account menu")
        (
            await page.click(
                menu.uia_id,
                expect=Expectation(
                    visible_control=VisibleControl(role="button", name="Switch account"),
                ),
            )
        ).require_verified()

        switch = await page.find(role="button", name="Switch account")
        (
            await page.click(
                switch.uia_id,
                expect=Expectation(
                    visible_control=VisibleControl(
                        role="button", name="Creator channel", scope="@demo-cooking"
                    ),
                ),
            )
        ).require_verified()
        with pytest.raises(UIAError) as error:
            await page.find(role="button", name="Creator channel")
        assert error.value.code == ErrorCode.AMBIGUOUS_ELEMENT

        selected = await page.find(role="button", name="Creator channel", scope="@demo-cooking")
        (
            await page.click(
                selected.uia_id,
                expect=Expectation(
                    visible_text="Active channel @demo-cooking",
                ),
            )
        ).require_verified()
        composer = await page.find(role="button", name="Upload video")
        (
            await page.click(
                composer.uia_id,
                expect=Expectation(
                    visible_text="Upload destination @demo-cooking",
                ),
            )
        ).require_verified()
