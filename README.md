# Python UIA

Python UIA discovers interactive controls in Chromium, gives them session-scoped IDs, and verifies browser actions. It uses async Playwright and works from Python, the command line, or a local HTTP API.

**Version 0.1.0a4** is an early alpha. The repository includes runnable samples for plain HTML, React, Vue, Svelte, HTMX, and open-shadow Web Components.

## Quick start

Clone the repository and run these commands from its root with Python 3.11 or newer and uv installed.

```shell
uv sync
uv run playwright install chromium
uv run python -m http.server 8000 --bind 127.0.0.1 --directory tests/fixtures
```

In a second terminal, scan the local test page.

```shell
uv run python-uia scan http://127.0.0.1:8000/
```

The JSON inventory shows roles, names, supported actions, viewport bounds, and UIA IDs. IDs belong to the live page that produced them. Use the SDK or local API when you want to scan and act in the same session.

## Tutorials

- [Run the same workflow across six web frameworks](docs/frameworks.md) and see how Python UIA handles a React rerender, an HTMX partial update, and open shadow DOM.
- [Discover controls and verify actions with Python](docs/python-sdk.md), including isolated profiles, filtering, and error handling.
- [Run the authenticated local HTTP API](docs/local-api.md) and submit a verified workflow.
- Inspect 148 public website entry points and replay local login, photo post, and story drafts. [Website automation catalog](sample-data/automation/README.md)
- See which YouTube and creator pages were accessible, plus the file-chooser and account-switch checks. [Creator access samples](sample-data/creator-access/README.md)
- Inspect and replay the captured workflows on Wikipedia, Python Docs, GitHub, MDN, and Stack Overflow. [Public-site sample data](sample-data/README.md)
- [Run the tests and compare with raw Playwright](benchmarks/README.md).

## Scope

The alpha supports native controls, common ARIA widgets, nested frames, and open shadow roots. Matching uses DOM and accessibility cues, with stable IDs or test IDs for safe reuse after a rerender. Browsing starts in compatibility mode. Configurable request filters can block hosts or resource types when you enable them.

Closed shadow DOM, canvas-only controls, additional framework coverage, and optional desktop, visual, and MCP integrations are tracked in the [development roadmap](ROADMAP.md).
