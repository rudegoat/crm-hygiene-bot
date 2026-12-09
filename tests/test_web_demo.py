"""Web demo polish: honest page, HTML 404s, and docs hidden unless flagged."""
from pathlib import Path

from fastapi.testclient import TestClient

from app import config
from app.main import create_app

ROOT = Path(__file__).resolve().parent.parent


def test_homepage_states_demo_outcome_and_key_field():
    html = TestClient(create_app()).get("/").text
    assert "prompt(" not in html
    assert "Nightly in production" not in html
    assert "real customers" not in html.lower()
    assert "Live demo instance on demo data" in html
    assert 'id="keyinput"' in html
    assert 'id="savekey"' in html
    assert 'id="lockstate"' in html
    assert ">Locked<" in html
    assert "gtm_demo_key" in html
    assert "localStorage" in html
    assert 'href="mailto:surajsantlaniwork@gmail.com"' in html
    assert "No key? Request access:" in html
    assert "access key field above" in html
    for number in ("168", "876", "341", "147", "288"):
        assert number in html


def test_readme_does_not_claim_a_production_customer_portal():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    lowered = readme.lower()
    assert "in production" not in lowered
    assert "production instance" not in lowered
    assert "real customers" not in lowered
    assert "live demo instance on demo data" in lowered


def test_browser_unknown_route_is_html_404():
    client = TestClient(create_app())
    res = client.get(
        "/no-such-page",
        headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
    )
    assert res.status_code == 404
    assert "text/html" in res.headers["content-type"]
    assert "Page not found" in res.text
    assert "Back to the demo" in res.text
    assert not res.text.lstrip().startswith("{")


def test_api_unknown_route_stays_json():
    client = TestClient(create_app())
    res = client.get("/no-such-page", headers={"Accept": "application/json"})
    assert res.status_code == 404
    assert res.json() == {"detail": "Not Found"}
    # curl / httpx default
    bare = client.get("/also-missing")
    assert bare.status_code == 404
    assert bare.json()["detail"] == "Not Found"


def test_invalid_access_key_stays_json(monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "expected")
    res = TestClient(create_app()).post(
        "/run",
        json={"dry_run": True},
        headers={"Accept": "text/html", "X-Webhook-Secret": "nope"},
    )
    assert res.status_code == 401
    assert res.headers["content-type"].startswith("application/json")
    assert res.json()["detail"] == "invalid access key"


def test_docs_hidden_unless_flag_set(monkeypatch):
    monkeypatch.setattr(config, "ENABLE_API_DOCS", False)
    client = TestClient(create_app())
    for path in ("/docs", "/redoc", "/openapi.json"):
        api = client.get(path, headers={"Accept": "application/json"})
        assert api.status_code == 404
        assert api.json() == {"detail": "Not Found"}
        page = client.get(path, headers={"Accept": "text/html"})
        assert page.status_code == 404
        assert "Page not found" in page.text

    monkeypatch.setattr(config, "ENABLE_API_DOCS", True)
    enabled = TestClient(create_app())
    assert enabled.get("/docs").status_code == 200
    assert enabled.get("/redoc").status_code == 200
    spec = enabled.get("/openapi.json")
    assert spec.status_code == 200
    assert spec.json()["info"]["title"] == "crm-hygiene-bot"


def test_health_still_json():
    res = TestClient(create_app()).get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_rate_limit_response_keeps_retry_after(monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(config, "WEBHOOK_SECRET", "")
    monkeypatch.setattr(ratelimit, "MAX_PER_WINDOW", 1)
    ratelimit._hits.clear()
    ratelimit._daily.clear()
    monkeypatch.setattr("app.main.run", lambda **kwargs: {"ok": True})
    client = TestClient(create_app())
    assert client.post("/run", json={"dry_run": True}).status_code == 200
    limited = client.post("/run", json={"dry_run": True})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
    assert "rate limited" in limited.json()["detail"]
    ratelimit._hits.clear()
    ratelimit._daily.clear()
