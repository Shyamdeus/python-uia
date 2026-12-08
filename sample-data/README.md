# Python UIA on public websites

The expanded [website automation catalog](automation/README.md) covers 148 social, creator, work, and commerce services and includes a local login and media-draft demo. The [creator access samples](creator-access/README.md) record YouTube and other creator entry points plus a local account switch.

On **7 December 2026**, Python UIA `0.1.0a2` ran five public-site workflows in headless Chromium. Each workflow opened a fresh anonymous session and used the same Python SDK documented in the repository. The run verified **9 browser actions**, found **2 additional controls**, and returned `AMBIGUOUS_ELEMENT` twice when the recipes deliberately asked it to find a duplicate label. [Batch index](captures/index.json)

| Site | Controls before → after | What Python UIA did | Capture |
| --- | ---: | --- | --- |
| Wikipedia | 33 → 1,487 | Found the hit-testable transparent language selector, selected English, filled the search field, and verified the result URL and article heading. | [Report](captures/wikipedia/report.json) · [Before](captures/wikipedia/before.jsonl) · [After](captures/wikipedia/after.jsonl) |
| Python Documentation | 80 → 305 | Reported two matching search boxes, selected the header field with `in_viewport=True`, and opened the library reference. | [Report](captures/python-docs/report.json) · [Before](captures/python-docs/before.jsonl) · [After](captures/python-docs/after.jsonl) |
| GitHub | 157 → 166 | Waited for the CPython file list, found the file combobox, and used a unique README link to open the file from below the fold. | [Report](captures/github/report.json) · [Before](captures/github/before.jsonl) · [After](captures/github/after.jsonl) |
| MDN Web Docs | 108 → 160 | Found the title-labeled search icon and desktop JavaScript button. It opened the menu, verified a link by its accessible name, and followed the JavaScript link. | [Report](captures/mdn/report.json) · [Before](captures/mdn/before.jsonl) · [After](captures/mdn/after.jsonl) |
| Stack Overflow | 329 → 334 | Reported duplicate Python tag links and verified the value entered into the search combobox. The recipe ends with the search field filled. | [Report](captures/stack-overflow/report.json) · [Before](captures/stack-overflow/before.jsonl) · [After](captures/stack-overflow/after.jsonl) |

Counts reflect the controls Python UIA found on those page loads. Labels, menus, cookie banners, and counts can vary with language, viewport, and updates to the sites.

## What changed in the engine

| Finding | Handling |
| --- | --- |
| Wikipedia's native language selector had zero opacity. The site's visual label sits over a real browser select. | The scanner includes a transparent native select when its sampled point receives pointer hits. The inventory reports `visually_rendered=false` and `hit_testable=true`. |
| Python Docs has header and footer controls with the same search name. | Use `find(role="searchbox", name="Quick search", in_viewport=True)` to search the current viewport. If candidates still tie, use another observed scope or have the caller resolve the ambiguity. |
| MDN's JavaScript menu button contains a hidden short label on desktop. Its search icon has a `title` with no visible text. | The scanner omits hidden descendants from normal names, respects explicitly referenced hidden labels, and falls back to the title when text is empty. |
| On MDN the menu link's accessible name is **See all JavaScript references**. A visible-text assertion using that full name timed out even though the menu opened. | Use `Expectation(visible_control=VisibleControl(role="link", name="See all JavaScript references"))`. Python UIA checks that the rendered, in-viewport control appears in its own inventory. |
| An early Python Docs run observed the new URL while the document was still committing. The following scan failed. | URL verification waits for `DOMContentLoaded` at the expected URL so the next scan can inspect the new document. |

GitHub's recipe waits for the file text before scanning. It keeps the viewport filter off for the uniquely named offscreen link, which Playwright scrolls into view during the click. On Stack Overflow, the editable search field reports role `combobox`. The `fill` capability identifies it as an input even though its role differs from Wikipedia's `searchbox`.

## Read the data

- [cases.json](cases.json) contains the role, name, optional scope or viewport filter, and expected outcome for each step.
- [captures/index.json](captures/index.json) records the engine and browser versions and links to the per-site reports. Each report records the initial HTTP status, the inventories, the checks attempted, and the engine evidence or error code.
- `before.jsonl` and `after.jsonl` have one record per detected control. They contain role, name, capabilities, bounds, visibility, and frame information from the public browser sessions. The matching report carries the page and session IDs shared by the records. The captured UIA IDs are examples of the original run's handles. Obtain current IDs from a new scan or lookup before acting.

## Replay

From the repository root, install the package and Chromium. Write your replay to a separate directory to compare it with the published capture.

```shell
uv sync
uv run playwright install chromium
uv run python sample-data/capture.py --output live-site-replay
```

To run one recipe, add `--site wikipedia`, `--site python-docs`, `--site github`, `--site mdn`, or `--site stack-overflow`.

The runner writes a report for each site and stops that site's recipe at the first unexpected check. If a layout or name changes, inspect the new inventory before editing the recipe. If the HTTP status indicates an error, the runner records the returned page and stops its actions.
