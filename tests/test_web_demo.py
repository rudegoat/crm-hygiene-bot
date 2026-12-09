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


def test_page_is_the_shared_product_shell():
    html = TestClient(create_app()).get("/").text
    assert "https://github.com/rudegoat/crm-hygiene-bot" in html
    assert "https://gtm-hub-bice.vercel.app" in html
    assert "https://in.linkedin.com/in/freelancersuraj" in html
    assert "https://github.com/rudegoat" in html
    assert "Built by Suraj Santlani" in html
    assert "Sample results" in html
    assert "Run live" in html
    assert "How it works" in html
    assert "Limits and honesty" in html
    assert 'id="tab-sample"' in html
    assert 'aria-selected="true"' in html
    assert 'id="walkthrough" hidden' in html
    assert 'preload="metadata"' in html
    assert "playsinline" in html
    assert 'src="/walkthrough.mp4"' in html
    assert "#4F46E5" in html
    assert "#FAFAFA" in html
    assert "Inter" in html
    assert 'data-metric="contacts">8<' in html
    assert "22 normalizations + 3 merges + 2 missing fields = 27 findings" in html
    assert "Sample data" in html
    for banned in ("BrightLoop", "Quartzlane", "Fernworks", "Holloway", "Saffron"):
        assert banned not in html


def test_page_does_not_embed_secrets(monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "super-secret-value")
    monkeypatch.setattr(config, "HUBSPOT_TOKEN", "pat-secret-value")
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/SECRETPATH")
    html = TestClient(create_app()).get("/").text
    sample = TestClient(create_app()).get("/sample").text
    for secret in ("super-secret-value", "pat-secret-value", "SECRETPATH"):
        assert secret not in html
        assert secret not in sample


def test_sample_endpoint_needs_no_key(monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "expected")
    res = TestClient(create_app()).get("/sample")
    assert res.status_code == 200
    body = res.json()
    assert body["sample"] is True
    assert body["findings"] == body["normalized"] + body["merged"] + body["skipped_missing"]


def test_walkthrough_is_absent_until_the_file_is_added():
    client = TestClient(create_app())
    assert client.head("/walkthrough.mp4").status_code == 404
    assert client.head("/walkthrough-poster.png").status_code == 404
    path = config.ROOT / "static" / "walkthrough.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    try:
        assert client.head("/walkthrough.mp4").status_code == 200
        body = client.get("/walkthrough.mp4")
        assert body.status_code == 200
        assert body.headers["content-type"].startswith("video/mp4")
    finally:
        path.unlink(missing_ok=True)


def test_run_rejects_oversized_body(monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(config, "WEBHOOK_SECRET", "")
    monkeypatch.setattr(config, "DEMO_MAX_BODY_BYTES", 64)
    ratelimit.reset()
    raw = b'{"dry_run": true, "pad": "' + (b"x" * 200) + b'"}'
    res = TestClient(create_app()).post(
        "/run",
        content=raw,
        headers={"Content-Type": "application/json"},
    )
    assert res.status_code == 413
    assert "too large" in res.json()["detail"].lower()


def test_run_rejects_a_limit_above_the_cap(monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(config, "WEBHOOK_SECRET", "k")
    monkeypatch.setattr(config, "DEMO_MAX_RECORDS", 10)
    ratelimit.reset()
    res = TestClient(create_app()).post(
        "/run",
        json={"dry_run": True, "limit": 11},
        headers={"X-Webhook-Secret": "k"},
    )
    assert res.status_code == 400
    assert "limit" in res.json()["detail"]


def test_seed_companies_do_not_reuse_real_names():
    from seed_messy_data import FICTIONAL_COMPANIES

    for name, domain, _industry in FICTIONAL_COMPANIES:
        assert domain.endswith(".example")
        assert "sample" in name.lower()
        lowered = name.lower()
        for banned in ("brightloop", "quartzlane", "fernworks", "holloway", "saffron"):
            assert banned not in lowered


def test_rate_limit_response_keeps_retry_after(monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(config, "WEBHOOK_SECRET", "")
    monkeypatch.setattr(ratelimit, "DEMO_RATE_PER_HOUR", 1)
    monkeypatch.setattr(ratelimit, "DEMO_DAILY_CAP", 100)
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("UPSTASH_REDIS_REST_TOKEN", raising=False)
    ratelimit.reset()
    monkeypatch.setattr("app.main.run", lambda **kwargs: {"ok": True})
    client = TestClient(create_app())
    assert client.post("/run", json={"dry_run": True}).status_code == 200
    limited = client.post("/run", json={"dry_run": True})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
    assert "rate limited" in limited.json()["detail"]
    assert "Too many live runs" in limited.json()["detail"]
    ratelimit.reset()
