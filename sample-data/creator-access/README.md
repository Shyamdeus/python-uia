# Creator access and account switching

Python UIA visited **28 public entry points** across YouTube and other creator services in separate anonymous Chromium sessions. It found controls on **25 pages** and recorded **504 controls**. Each visit saved a response report and, where available, the detected controls as JSONL. [All 28 entry points](SITES.md) · [Run index](captures/index.json)

## Live findings

| Entry point | Result |
| --- | --- |
| **YouTube public search** | Python UIA filled the search control, submitted the query, and verified the results URL and the Search filters button. [Search report](public-actions/youtube-search/report.json) |
| **YouTube sign-in** | Clicking Sign in reached the Google identifier field. Studio, Upload, and Account settings also redirected to Google sign-in on direct navigation, each with HTTP 200. [Sign-in action](public-actions/youtube-sign-in/report.json) · [Studio](captures/youtube-studio/report.json) · [Upload](captures/youtube-upload/report.json) · [Account settings](captures/youtube-account/report.json) |
| **Vimeo uploader** | Clicking Select files emitted a real Chromium file-chooser event. The probe stopped at the chooser with zero files selected. [Chooser report](file-chooser/vimeo-file-chooser/report.json) |
| **Pinterest creation** | The Pin creation URL redirected to Pinterest’s home page. Python UIA then opened the public login dialog and verified its email field. [Redirect](captures/pinterest-create/report.json) · [Login modal](public-actions/pinterest-login-modal/report.json) |
| **Twitch dashboard** | The dashboard URL stayed in place and returned HTTP 200 while the page presented a Twitch login dialog. [Inventory and report](captures/twitch-dashboard/report.json) |
| **Meta Business Suite and Dailymotion** | Meta Business Suite landed on its login page. Dailymotion Studio landed on its public homepage, where Python UIA found an Upload control. [Meta](captures/meta-business/report.json) · [Dailymotion](captures/dailymotion-studio/report.json) |
| **Animoto, TikTok Studio, and Mux** | Animoto returned HTTP 403 with a CloudFront server header. TikTok Studio reset the connection before an HTTP response. Mux returned HTTP 200 and yielded an empty inventory in this run. [Animoto](captures/animoto/report.json) · [TikTok Studio](captures/tiktok-studio/report.json) · [Mux](captures/mux/report.json) |

**Handling these cases.** Use `page.navigate(url)` to separate the HTTP outcome from control discovery. A successful response can contain a sign-in form, an account chooser, or a public landing page. Before a creator operation, verify the expected account and composer controls. Treat an access denial, confirmed challenge, or rate limit as its own result. The server header records the responding infrastructure and is insufficient to attribute a denial to a specific rule. The catalog labels sign-in redirects using known host and path patterns, while modal-only gates can appear in the inventory. [Cloudflare challenge response marker](https://developers.cloudflare.com/cloudflare-challenges/challenge-types/challenge-pages/detect-response/)

## Account switching after the user signs in

Use a named profile for each independent login. When one login can access several channels or Pages, open the member picker within that session and select the intended destination by its handle or another unique identifier. Then verify the destination again in the composer. YouTube documents a channel picker for channels associated with the same account. [YouTube channel switching](https://support.google.com/youtube/answer/3046356?co=GENIE.Platform%3DDesktop&hl=en)

In our local signed-in fixture, two channels shared the display name **Creator channel**. Python UIA opened the account menu and picker, returned `AMBIGUOUS_ELEMENT` on the unscoped lookup, selected `@demo-cooking` by scope, and verified that the upload destination matched the handle. The fixture starts from an authenticated workspace. Live channel switching requires a user-signed-in session. [Recorded switch workflow](account-switch/channel-switch/report.json) · [Replay case](account-switch-cases.json)

## Reproduce

Run these from the repository root. The optional `--site` argument selects one entry point. The public action cases include the Vimeo chooser probe.

```shell
uv sync
uv run playwright install chromium
uv run python sample-data/scan_catalog.py --catalog sample-data/creator-access/catalog.json --settle-ms 1400 --concurrency 4 --output live-site-replay/creator
uv run python sample-data/capture.py --cases sample-data/creator-access/public-cases.json --output live-site-replay/creator-actions
```

For the local switch test, run the fixture server in one terminal and the replay in another.

```shell
uv run python -m http.server 8135 --bind 127.0.0.1 --directory tests/fixtures
```

```shell
uv run python sample-data/capture.py --cases sample-data/creator-access/account-switch-cases.json --output live-site-replay/account-switch
```
