# Website automation catalog

Python UIA attempted **148 distinct services** in fresh anonymous Chromium sessions. It captured at least one control on **103** services. The data includes **4,641 control records** across the selected reports, including controls found on HTTP error pages. The other outcomes were 35 HTTP errors, five empty inventories, three scan errors, and two navigation errors.

[All 148 sites and their reports](SITES.md) · [Combined JSON with attempt history](results.json) · [Catalog inputs](catalog.json)

| Group | Attempted | Pages with controls |
| --- | ---: | ---: |
| Social networks and communities | 33 | 23 |
| Media and creator tools | 32 | 20 |
| Publishing and social scheduling | 26 | 21 |
| Workspaces, files and forms | 28 | 21 |
| Marketplaces and storefronts | 29 | 18 |
| **Total** | **148** | **103** |

## Social entry points

| Site | What Python UIA actually reached |
| --- | --- |
| Instagram | Detected 21 controls, including an editable account identifier and password field. The capture is the public login page. [Report](recheck/instagram/report.json) |
| Facebook | Detected 37 controls, including two editable login fields. The page rendered in Tamil, so use the labels in the inventory for that locale. [Report](captures/facebook/report.json) |
| Meta Business Suite | Chromium reached the business sign-in page, where Python UIA found 19 controls. [Report](captures/meta-business/report.json) |
| YouTube Studio | Redirected to Google sign-in. Python UIA found the account identifier, the Next button, and other sign-in controls. [Report](captures/youtube-studio/report.json) |
| Pinterest | Detected 14 controls on its public account entry page. [Report](recheck/pinterest/report.json) |
| LinkedIn | Captured 23 controls on its public sign-in page. [Report](captures/linkedin/report.json) |
| X | The login URL returned HTTP 403 in this run. [Report](captures/x/report.json) |
| TikTok | Navigation to the creator upload URL failed in this run. [Report](captures/tiktok/report.json) |

A follow-up run verified entry of a synthetic account identifier in the real Instagram, Facebook, LinkedIn, and YouTube Studio login fields. Each run ended with the identifier field filled and the form unsubmitted. [Four verified login-field checks](public-login/index.json) · [Runnable recipes](login-cases.json)

The live catalog checks public entry pages. A scan can find fields, links, or an access prompt. Signed-in behavior needs its own test with a designated account. The candidate-workflow column describes why a service was selected. The English signal matches in a report are hints for reading the inventory, so confirm a control's role and capability before acting. For example, Instagram's reference to contact uploading is a help link.

For a live run, use the site's rendered locale and wait for its known readiness signal before acting. Use exact role and name with a scope or viewport filter if several controls match. Treat HTTP errors and unresolved sign-in pages as stopping points. Creator platforms describe their signed-in flows in their own documentation. [Meta Business Suite posts and stories](https://en-gb.facebook.com/business/learn/lessons/introduction-meta-business-suite) · [YouTube Studio upload flow](https://support.google.com/youtube/answer/57407)

## Verify the complete workflow locally

The loopback creator demo uses a synthetic account and a generated PNG. Python UIA verified **13 actions**, including entering credentials, signing in, opening both composers, entering captions, attaching the image, and submitting the two drafts to the demo server. The post uses a native file input. The story uses a button that opens a file chooser connected to a hidden input. The server receipt confirms it received the image bytes. [Local demo source](../social_demo.py) · [Verification report](local-demo.json)

In your Python workflow, call `await page.upload(control.uia_id, photo_path, expect=...)` with the ID of the file input or a button that opens the chooser. Python UIA compares the browser's selected files with the requested filenames and sizes. Supply a preview, receipt, or another application-specific condition to verify what happened after attachment.

## Replay

From the repository root, install the package and Chromium. Select the services you want to inspect, or omit the `--site` flags for all 148 catalog entries.

```shell
uv sync
uv run playwright install chromium
uv run python sample-data/scan_catalog.py --site instagram --site youtube-studio --settle-ms 1600 --output live-site-replay/social
uv run python sample-data/capture.py --cases sample-data/automation/login-cases.json --output live-site-replay/login-fields
uv run python sample-data/social_demo.py --output live-site-replay/local-demo.json
```

The run writes a per-site JSON report and a JSONL file when the browser produced an inventory. The published data preserves the [initial batch](captures/index.json), [rechecks of empty and interrupted scans](recheck/index.json), and [additional services](additional/index.json). The [combined results](results.json) selects a successful observation when available and retains each attempt. The captures record engine versions and may change with site layout, locale, region, and access policy.
