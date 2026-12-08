# Python UIA development roadmap

## Alpha status

Version 0.1.0a4 includes the browser foundation, DOM scanner, verified actions, frame and open shadow-root inspection, named session profiles, CLI, and authenticated local API. Six runnable framework fixtures and five anonymous public-site workflows cover the current compatibility examples. The [website automation catalog](sample-data/automation/README.md) adds 148 public entry pages and a verified local login and media workflow. The [creator access samples](sample-data/creator-access/README.md) cover 28 additional entry checks and a verified local channel switch. See the [public-site sample data](sample-data/README.md) and [benchmark guide](benchmarks/README.md) for the original checks.

The milestones below retain the original acceptance targets. Broader framework and UI-library coverage, headed benchmark runs, full persistent browser profiles, and optional MCP, desktop, and vision work remain roadmap items.

## Architecture

- **Browser runtime** — Async Playwright with Chromium in headed and headless modes. Use isolated contexts for separate sessions and dedicated profile directories when full persistence is needed. Keep cookies, storage, permissions, and element inventories scoped to each session. Request reauthentication when a saved session expires.
- **Element discovery** — Read native tags, accessibility roles and names, focusability, editable state, and hit-testing results. Record which actions each visible control supports. Treat custom controls, dynamic pages, frames, and shadow DOM as distinct test cases.
- **Element references** — Assign opaque IDs scoped to a session and document. Resolve each ID immediately before acting. Use stable attributes and accessibility information to match controls across rerenders. Invalidate references after navigation and report ambiguous matches.
- **Action execution** — Use native Playwright actions and check explicit postconditions such as a new URL, a changed field value, or a visible confirmation. Retry transient failures only where repeating the action is safe. Keep the outcome of each workflow independent.
- **Automation interfaces** — Start with a typed async Python API and a CLI that can export the inventory as JSON. Add a versioned local HTTP API and optional agent interfaces after the core workflow is stable.
- **Request filtering** — Make filtering configurable. Test against fixtures with known ads, trackers, and unsolicited popups, alongside essential scripts, sign-in, and expected new tabs. Preserve site access controls and account for legitimate authentication flows.

## Milestones

| Milestone | Scope | Completion criteria |
| --- | --- | --- |
| M0 · Browser foundation | Package and CLI, local fixture server, Chromium adapter, named profiles, and session lifecycle | Launch and close in both modes. Run three isolated accounts concurrently, restore supported sign-in state, and reject cross-session element references. |
| M1 · Element discovery | Typed JSON inventory, local compatibility fixtures, request filtering, and verified click and fill | Meet the standard discovery targets, pass 50 click and fill cases, preserve essential fixture requests, and keep password values out of the inventory. |
| M2 · Reliable actions | Ranked target resolution, select, check, press, bounded waits, and typed errors | Meet the action success target with zero observed wrong-target actions. Report ambiguous references and verify that retries do not duplicate submissions. |
| M3 · Dynamic interfaces | Incremental inventory updates, nested frames, open shadow DOM, dialogs, and virtual lists | Meet discovery and update targets on supported fixtures. Invalidate stale references on navigation. |
| M4 · API and jobs | Python SDK, local HTTP API, bounded concurrency, cancellation, and per-session results | Run form entry, navigation, and table selection through both interfaces. Pass isolation tests and redact credentials from logs. |
| M5 · Alpha release | Reproducible benchmarks, profiling, packaging, and installation guide | Publish baseline comparisons, raw results, environment details, and observed limitations. Pass the core milestone criteria. |
| M6 · Optional extensions | MCP integration, multi-tab workflows, visual fallback, and desktop inspection | Verify outcomes in multi-tab workflows and report low-confidence visual targets. |

## Compatibility fixtures

Use local, version-pinned examples with labeled controls, expected outcomes, and cases that should be excluded. Start with native HTML and JavaScript, then cover React and Next.js, Vue and Nuxt, Angular, Svelte, and Web Components. Expand to jQuery, Blazor, Livewire, HTMX, Alpine.js, and WordPress. Include native controls and examples from Bootstrap, Tailwind, Material UI, Ant Design, Radix, shadcn/ui, and Chakra UI. Evaluate canvas-based controls separately as part of the optional visual fallback.

## Benchmarks

Compare Python UIA with raw Playwright on matched Chromium versions in headed and headless modes, with installed Chrome as an additional baseline. Use deterministic local fixtures and authorized staging scenarios. Record cold and warm timings, median and p95 latency, failures, CPU, and memory. Report results for 1, 3, 5, and 10 concurrent sessions, including throughput, restore time, and failure isolation.

These are proposed acceptance targets. Measurements start with the prototype.

| Metric | Target |
| --- | --- |
| Standard control discovery | At least 98% recall and 95% precision on labeled fixtures |
| Complex control discovery | At least 90% recall on supported fixtures |
| Initial scan | p95 at or below 500 ms for 5,000 DOM nodes |
| Incremental update | p95 at or below 200 ms after mutations settle |
| Verified actions | At least 99% success across 300 deterministic supported actions |
| Isolation | Zero observed cross-account state leaks or misrouted actions across 300 mixed-session actions |
