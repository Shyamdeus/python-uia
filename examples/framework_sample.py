import argparse
import asyncio

from python_uia import UIA, Expectation, Session

FRAMEWORKS = ("plain", "react", "vue", "svelte", "htmx", "web-components")


async def save_draft(session: Session, url: str, title: str) -> dict[str, str]:
    page = await session.new_page()
    await page.goto(url)
    await page.wait_for(Expectation(visible_text="Save draft"))

    save = await page.find(role="button", name="Save draft")
    field = await page.find(role="textbox", name="Draft title")
    (await page.fill(field.uia_id, title)).require_verified()
    # The React sample replaces this button when the title changes.
    result = await page.click(save.uia_id, expect=Expectation(visible_text="Draft saved"))
    result.require_verified()
    return {"url": page.url, "result": result.status, "element_id": save.uia_id}


async def main(base: str, frameworks: list[str], headed: bool) -> None:
    async with UIA(headless=not headed) as uia:
        for framework in frameworks:
            async with uia.session() as session:
                result = await save_draft(
                    session, f"{base.rstrip('/')}/{framework}", "Example draft"
                )
                print(f"{framework}: {result['result']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run the same workflow across the framework examples."
    )
    parser.add_argument("--base", default="http://127.0.0.1:5173")
    parser.add_argument("--framework", action="append", choices=FRAMEWORKS)
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.base, args.framework or list(FRAMEWORKS), args.headed))
