# Control Python UIA through the local HTTP API

The optional server binds to `127.0.0.1`. Every HTTP or WebSocket request requires a bearer token. The server controls a local browser and its sessions, so keep the token in your environment.

## Start the API

Install the optional dependencies and generate a local token. In PowerShell 7, run the following from the repository root.

```powershell
uv sync --extra api
uv run playwright install chromium
$env:PYTHON_UIA_TOKEN = uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
Start-Job -ScriptBlock { uv run python-uia serve } -WorkingDirectory (Get-Location).Path
```

To keep the server in the foreground instead, run `uv run python-uia serve` from a terminal with the same token set. Start the test site in a separate terminal.

```shell
uv run python -m http.server 8000 --bind 127.0.0.1 --directory tests/fixtures
```

## Start a session and verify a click

Use the PowerShell session with the token set.

```powershell
$base = 'http://127.0.0.1:8765/v1'
$headers = @{ Authorization = "Bearer $env:PYTHON_UIA_TOKEN" }
$session = Invoke-RestMethod "$base/sessions" -Headers $headers -Method Post -ContentType application/json -Body '{}'
$sessionUrl = "$base/sessions/$($session.session_id)"
$page = Invoke-RestMethod "$sessionUrl/pages" -Headers $headers -Method Post
$pageUrl = "$sessionUrl/pages/$($page.page_id)"

Invoke-RestMethod "$pageUrl/navigate" -Method Post -Headers $headers -ContentType application/json -Body '{"url":"http://127.0.0.1:8000/"}'
$inventory = Invoke-RestMethod "$pageUrl/inventory" -Headers $headers
$save = $inventory.elements | Where-Object name -EQ 'Save preferences'
$action = @{
    uia_id = $save.uia_id
    action = 'click'
    expect = @{ visible_text = 'Saved 1' }
} | ConvertTo-Json
Invoke-RestMethod "$pageUrl/actions" -Method Post -Headers $headers -ContentType application/json -Body $action
Invoke-RestMethod $sessionUrl -Method Delete -Headers $headers
```

The action result should have `status=verified` and evidence `visible_text`. Fetch `GET /v1/schema` with the bearer token for the complete OpenAPI schema.

To run a workflow as a job, create a profile with `POST /v1/profiles`, then send the returned `profile_id`, a URL, and a list of role-and-name action steps to `POST /v1/jobs`. Click and press steps need explicit outcomes. An action can set `expect.visible_control` with a `role` and `name` to check for an in-viewport control by its accessible name. A workflow step can set `in_viewport: true` to resolve an in-viewport target when the same label appears elsewhere. Poll `GET /v1/jobs/{job_id}` for the result. For live inventory differences, connect to `/v1/sessions/{session_id}/pages/{page_id}/events` with a WebSocket client that can send the Authorization header.

In the PowerShell session where you used `Start-Job`, stop the API with `Stop-Job -Id <id>`, using the job ID printed at startup.
