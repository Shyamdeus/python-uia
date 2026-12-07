# Tests and browser benchmarks

From the repository root, install the test and application dependencies, then build the fixture sites.

```shell
uv sync --extra dev --extra api --extra persist
uv run playwright install chromium
npm --prefix examples/frameworks ci
npm --prefix examples/frameworks run build
uv run pytest -ra
uv run ruff check .
uv run mypy
```

The suite launches Chromium against loopback test sites. It covers action verification, stale and ambiguous references, incremental inventories, open shadow DOM and cross-origin frames, named profile locking and state restore, concurrent jobs, request filtering, the HTTP API, and all six framework samples.

## Reproduce the performance comparison

```shell
uv run python -m benchmarks.compare --samples 30 --warmup 5
```

The harness runs each variant on a deterministic, 5,000-element local form. It records navigation, discovery, mutation update, and verified workflow timings separately. The raw Playwright baseline uses explicit selectors. The native-probe variant also measures a simple DOM inventory. The probe covers basic native controls and uses the same explicit selectors for its workflow.

Each variant opens a fresh browser and warms up before collecting repeated measurements. The harness records per-navigation samples within the same browser and a memory snapshot at the end of each variant. Use `--mode bundled-headed`, `--mode chrome-headless`, or `--mode chrome-headed` to add comparisons. Installed Chrome modes require Google Chrome.

## Published alpha measurements

The original 0.1.0a1 Windows run used Python 3.14, Playwright 1.65, and 75 measured repetitions after five warmups per browser and implementation.

| Python UIA browser mode | Initial scan p95 | Mutation update p95 | Verified actions |
| --- | ---: | ---: | ---: |
| Bundled Chromium, headless | 21.03 ms | 11.85 ms | 300/300 |
| Installed Chrome, headless | 31.08 ms | 17.15 ms | 300/300 |

The raw output includes the matched Playwright baselines, versions, and all per-run samples. [Headless browser results](results/windows-headless.json)

The separate session benchmark compares Python UIA and raw Playwright at 1, 3, 5, and 10 concurrent profiles. It checks that each context starts empty and reads back the marker for its own cookie and storage. In the 10-profile fixture run, Python UIA verified all 300 actions. [Concurrent session results](results/windows-sessions.json)

```shell
uv run python -m benchmarks.sessions --iterations 15
```

The measurements describe these fixtures and their Windows environment. Repeat with representative staging sites, more control families, and headless and headed comparisons before generalizing the results.
