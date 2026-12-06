from pathlib import Path
from time import monotonic, sleep

from fastapi.testclient import TestClient

from python_uia import UIA
from python_uia.api import create_app

TOKEN = "local-fixture-token-no-real-account"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def test_api_action_events_and_job(tmp_path: Path, site: str) -> None:
    app = create_app(UIA(profiles_dir=tmp_path, timeout_ms=5_000), token=TOKEN)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/v1/sessions").status_code == 401
        assert client.get("/v1/schema", headers=HEADERS).is_success
        session = client.post("/v1/sessions", json={}, headers=HEADERS)
        assert session.status_code == 201, session.text
        prefix = f"/v1/sessions/{session.json()['session_id']}"
        page = client.post(prefix + "/pages", headers=HEADERS)
        assert page.status_code == 201, page.text
        prefix += f"/pages/{page.json()['page_id']}"
        navigated = client.post(prefix + "/navigate", json={"url": site}, headers=HEADERS)
        assert navigated.status_code == 204, navigated.text
        with client.websocket_connect(
            "ws://127.0.0.1" + prefix + "/events", headers=HEADERS
        ) as socket:
            assert any(
                item["name"] == "Save preferences" for item in socket.receive_json()["added"]
            )
        inventory = client.get(prefix + "/inventory", headers=HEADERS).json()
        field = next(item for item in inventory["elements"] if item["name"] == "Email address")
        action = client.post(
            prefix + "/actions",
            json={"uia_id": field["uia_id"], "action": "fill", "value": "sample@example.invalid"},
            headers=HEADERS,
        )
        assert action.json()["status"] == "verified", action.text
        assert client.delete(prefix, headers=HEADERS).status_code == 204
        assert client.get(prefix + "/inventory", headers=HEADERS).status_code == 404

        profile = client.post("/v1/profiles", json={"alias": "local test"}, headers=HEADERS)
        assert profile.status_code == 201, profile.text
        job = client.post(
            "/v1/jobs",
            json={
                "profile_id": profile.json()["profile_id"],
                "url": site,
                "steps": [
                    {
                        "role": "textbox",
                        "name": "Email address",
                        "action": "fill",
                        "value": "fixture@example.invalid",
                    },
                    {
                        "role": "button",
                        "name": "Save preferences",
                        "action": "click",
                        "expect": {"visible_text": "Saved 1"},
                    },
                ],
            },
            headers=HEADERS,
        )
        assert job.status_code == 202, job.text
        deadline = monotonic() + 10
        while monotonic() < deadline:
            status = client.get("/v1/jobs/" + job.json()["job_id"], headers=HEADERS).json()
            if status["state"] != "pending":
                break
            sleep(0.05)
        assert status["state"] == "completed", status
        assert [item["status"] for item in status["result"]["value"]] == ["verified", "verified"]
