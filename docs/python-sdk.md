# Discover and verify browser actions with Python

From the repository root, install the library and Chromium, then start the native test site.

```shell
uv sync
uv run playwright install chromium
uv run python -m http.server 8000 --bind 127.0.0.1 --directory tests/fixtures
```

Save this as `first_workflow.py` in the repository root and run `uv run python first_workflow.py` in a second terminal.

```python
import asyncio

from python_uia import UIA, Expectation


async def main():
    async with UIA() as uia, uia.session() as session:
        page = await session.new_page()
        await page.goto("http://127.0.0.1:8000/")
        inventory = await page.scan()
        print(f"Found {len(inventory.elements)} controls")

        email = await page.find(role="textbox", name="Email address")
        (await page.fill(email.uia_id, "demo@example.invalid")).require_verified()

        button = await page.find(role="button", name="Save preferences")
        result = await page.click(button.uia_id, expect=Expectation(visible_text="Saved 1"))
        result.require_verified()
        print(result.status)


asyncio.run(main())
```

## How the engine works

1. `goto()` opens the page and returns the document's HTTP status when available. For a client-rendered app, use `wait_for(Expectation(visible_text="..."))` when a control appears later.
2. `scan()` reads rendered native controls and accessibility cues across available frames and open shadow roots. It returns a typed inventory. A mutation observer marks a frame for rescanning when its DOM changes. Use `scan(fresh=True)` to refresh every frame on demand.
3. `find()` matches a role, name, and optional scope. If two table rows say **Edit**, choose a scope such as `scope="beta"` based on the inventory. Use `in_viewport=True` to distinguish a visible search field from an offscreen duplicate.
4. The action verifies that the referenced control still exists and supports the operation. A unique stable key and matching control identity can preserve a reference when a framework replaces a node. References expire on navigation and belong to a single page and session.
5. `fill()`, `select()`, and `check()` check the resulting control value. A click or key press can verify exact visible text, an exact URL after `DOMContentLoaded`, or a rendered control with a given role and accessible name. Use `Expectation(visible_control=VisibleControl(role="link", name="See all JavaScript references"))` to verify the menu link in the MDN sample. Import `VisibleControl` from `python_uia`.

A result can be `verified`, `executed` without a requested outcome, `unverified` when an attempted action has an uncertain result, or `failed` before dispatch. An unverified click may have changed the page. Inspect the page state before deciding whether to repeat it. The SDK never automatically replays actions.

UIA IDs and reported rectangle coordinates refer to the document as scanned. Bounds for iframe controls use the iframe viewport. The scanner records transparent native selects if they receive pointer hits and marks them with `visually_rendered=False`. In-page styles, menus, and overlays can affect actionability after the scan, so action execution checks the live element.

## Diagnose an access problem

Use `await page.navigate(url)` for a typed `NavigationResult`. It reports the final URL, HTTP status, outcome, and any server or `Retry-After` header. A confirmed Cloudflare challenge reports `challenge`, including when its HTTP status is successful. Inspect the destination and controls before acting on a loaded page. The existing `goto()` method still returns the HTTP status. [Creator access samples](../sample-data/creator-access/README.md)

## Attach media and verify the application response

Find a native file input by role and name, or find the button that opens its file chooser. Call `await page.upload(control.uia_id, photo_path, expect=Expectation(visible_text="Image attached"))`. The action verifies selected filenames and sizes. The supplied condition checks the application's response after attachment. Use `await page.probe_file_chooser(control.uia_id)` to verify that a trigger opens a chooser while leaving file selection to a separate action. The [creator demo](../sample-data/automation/README.md) shows both attachment styles and a server receipt for post and story drafts.

## Work with named profiles

Install persistence support with `uv sync --extra persist` and use an available OS keyring. Profile metadata lives in a local database. Explicitly saved cookies, local storage, and supported IndexedDB are encrypted before being written to disk, using a key from that keyring.

```python
async with UIA(headless=False) as uia:
    profile = next((p for p in uia.list_profiles() if p.alias == "Training"), None)
    profile = profile or uia.create_profile("Training")

    async with uia.session(profile.profile_id) as session:
        page = await session.new_page()
        await page.goto("http://127.0.0.1:8000/session.html")
        marker = await page.find(name="Account marker")
        (await page.fill(marker.uia_id, "training")).require_verified()
        save = await page.find(name="Save marker")
        (
            await page.click(save.uia_id, expect=Expectation(visible_text="Current: training"))
        ).require_verified()
        await uia.save_session(session.session_id)
```

This example uses the `UIA` and `Expectation` imports from the first script and belongs in an async function. To check restoration, open the same named profile in a new runtime and load `/session.html`. The page will display **Current: training** before you enter any value. A profile can be open in one browser session at a time. For separate tasks, `run_many(profile_ids, workflow, max_concurrency=3)` starts independent isolated sessions and returns one result per profile.

## Configure request filtering

Use `FilterPolicy(mode="balanced", blocked_hosts=("tracker.example.invalid",))` as the `filtering` argument to `UIA()`. Balanced uses the supplied host and resource-type rules. Strict also blocks subresources from a host different from the top-level page unless allowlisted. Compatibility mode leaves requests unchanged. Filtering modes disable service workers so intercepted workflows may behave differently. Test your login and other critical flows when configuring rules.

For more on authentication-state coverage and browser interaction semantics, see the Playwright guides. [Authentication state](https://playwright.dev/python/docs/auth) · [Network interception](https://playwright.dev/python/docs/network)
