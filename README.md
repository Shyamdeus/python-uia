# Python UIA

Python UIA (User Interface Automation) is a planned Python library for browser automation. It will discover interactive controls, assign them references that scripts can use, and verify the outcome of each action. The first release will build on Chromium and Playwright.

**Project status** — Planning. This repository contains the design and development roadmap. The first milestone is a runnable browser foundation.

## Planned capabilities

- Discover buttons, links, form fields, and custom controls from the rendered DOM and accessibility information.
- Return a structured inventory and let scripts click, fill, and select controls through session-scoped references.
- Run workflows in isolated browser sessions with named profiles and explicit account selection.
- Verify outcomes such as a visible confirmation or a changed field value, and report stale or ambiguous targets.
- Test against local fixtures for popular web frameworks and UI libraries, with optional filtering for known ads and trackers.

See the [development roadmap](ROADMAP.md) for the architecture, milestone criteria, and benchmark plan.
