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
    assert "private CRM records are not public" in html
    assert 'id="keyinput"' in html
    assert 'id="savekey"' in html
    assert 'id="lockstate"' in html
    assert ">Locked<" in html
    assert "gtm_demo_key" in html
    assert "localStorage" in html
    assert "Remember on this device" in html
    assert 'href="mailto:surajsantlaniwork@gmail.com"' in html
    assert "No key? Request access:" in html
    assert "Suraj issues this key" in html
    assert "access key field above" in html
    assert 'type="text"' in html
    assert 'inputmode="url"' in html
    assert 'type="url"' not in html
    assert 'value="stripe.com"' in html
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for number in ("168", "876", "341", "147", "288"):
        assert number in readme
        assert f">{number}<" not in html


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
    assert 'id="honesty"' in html
    assert 'id="tab-sample"' in html
    assert 'id="tab-live"' in html
    assert 'id="tab-live" aria-controls="panel-live" aria-selected="true"' in html
    assert "Use your own keys" in html
    assert "Try it live" in html
    assert "max-width: 1120px" in html
    assert "font-size: 48px" in html
    assert "line-height: 56px" in html
    assert "font-size: 34px" in html
    assert "Real run on 12 Dec 2026" in html
    assert 'id="walkthrough" hidden' in html
    assert 'preload="metadata"' in html
    assert "playsinline" in html
    assert 'src="/walkthrough.mp4"' in html
    assert 'poster="/walkthrough-poster.png"' in html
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


def test_walkthrough_files_are_served():
    client = TestClient(create_app())
    video_path = config.ROOT / "static" / "walkthrough.mp4"
    poster_path = config.ROOT / "static" / "walkthrough-poster.png"
    video = client.get("/walkthrough.mp4")
    assert video.status_code == 200
    assert video.headers["content-type"].startswith("video/mp4")
    assert video.content == video_path.read_bytes()
    poster = client.get("/walkthrough-poster.png")
    assert poster.status_code == 200
    assert poster.headers["content-type"].startswith("image/png")
    assert poster.content == poster_path.read_bytes()
    assert client.head("/walkthrough.mp4").status_code == 200
    assert client.head("/walkthrough-poster.png").status_code == 200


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


def test_byok_normalizes_a_bare_domain_and_does_not_use_the_owner_portal(monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(config, "WEBHOOK_SECRET", "owner-key")
    monkeypatch.setattr(config, "HUBSPOT_TOKEN", "pat-owner-secret")
    ratelimit.reset()
    seen = {}

    def fake(domain):
        seen["domain"] = domain
        return {
            "mode": "public_page",
            "domain": domain,
            "findings": 0,
            "rows": [],
            "would_write": [],
            "page_title": "Content Torque",
            "source_url": f"https://{domain}/",
        }

    def boom(**kwargs):
        raise AssertionError(f"owner portal was called: {kwargs}")

    monkeypatch.setattr("app.main.audit_public_page", fake)
    monkeypatch.setattr("app.main.run", boom)
    secret = "sk-ant-do-not-log"
    res = TestClient(create_app()).post(
        "/run",
        json={"auth": "byok", "domain": "www.contenttorque.com", "anthropic_api_key": secret},
        headers={"X-Webhook-Secret": "wrong", "Accept": "application/json"},
    )
    assert res.status_code == 200
    assert res.json()["domain"] == "contenttorque.com"
    assert seen["domain"] == "contenttorque.com"
    assert secret not in res.text
    assert "pat-owner-secret" not in res.text
    ratelimit.reset()


def test_byok_rejects_a_bad_domain_without_echoing_it(monkeypatch):
    from app import ratelimit

    ratelimit.reset()
    called = []
    monkeypatch.setattr("app.main.audit_public_page", lambda domain: called.append(domain))
    res = TestClient(create_app()).post(
        "/run",
        json={"auth": "byok", "domain": "not a url"},
    )
    assert res.status_code == 400
    assert "stripe.com" in res.json()["detail"]
    assert "not a url" not in res.json()["detail"]
    assert called == []
    ratelimit.reset()


def test_byok_rate_limit_is_looser_than_the_owner_cap(monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(config, "WEBHOOK_SECRET", "")
    monkeypatch.setattr(ratelimit, "DEMO_RATE_PER_HOUR", 1)
    monkeypatch.setattr(ratelimit, "DEMO_DAILY_CAP", 100)
    monkeypatch.setattr(ratelimit, "DEMO_BYOK_RATE_PER_HOUR", 2)
    monkeypatch.setattr(ratelimit, "DEMO_BYOK_DAILY_CAP", 100)
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("UPSTASH_REDIS_REST_TOKEN", raising=False)
    ratelimit.reset()
    monkeypatch.setattr(
        "app.main.audit_public_page",
        lambda domain: {"mode": "public_page", "domain": domain, "rows": []},
    )
    monkeypatch.setattr("app.main.run", lambda **kwargs: {"ok": True, "portal": True})
    client = TestClient(create_app())
    assert client.post("/run", json={"dry_run": True}).status_code == 200
    assert client.post("/run", json={"dry_run": True}).status_code == 429
    first = client.post("/run", json={"auth": "byok", "domain": "stripe.com"})
    second = client.post("/run", json={"auth": "byok", "domain": "www.stripe.com/about"})
    third = client.post("/run", json={"auth": "byok", "domain": "stripe.com"})
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["domain"] == "stripe.com"
    assert third.status_code == 429
    assert "2 runs per IP per hour" in third.json()["detail"]
    ratelimit.reset()


def test_legacy_run_without_auth_still_uses_the_portal(monkeypatch):
    from app import ratelimit

    ratelimit.reset()
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "")
    seen = {}

    def fake(**kwargs):
        seen.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr("app.main.run", fake)
    res = TestClient(create_app()).post("/run", json={"dry_run": True})
    assert res.status_code == 200
    assert seen["dry_run"] is True
    assert seen["domain"] is None
    ratelimit.reset()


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
