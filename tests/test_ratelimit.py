import pytest

from app import ratelimit
from app.ratelimit import RateLimited, check, client_id_from


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("UPSTASH_REDIS_REST_TOKEN", raising=False)
    ratelimit.reset()
    yield
    ratelimit.reset()


def test_hourly_limit_trips_then_reports_retry_after(monkeypatch):
    monkeypatch.setattr(ratelimit, "DEMO_RATE_PER_HOUR", 3)
    monkeypatch.setattr(ratelimit, "DEMO_DAILY_CAP", 100)
    for _ in range(3):
        check("1.2.3.4")
    with pytest.raises(RateLimited) as exc:
        check("1.2.3.4")
    assert exc.value.scope == "hourly"
    assert exc.value.retry_after > 0
    assert "rate limited" in str(exc.value)


def test_hourly_limit_is_per_ip(monkeypatch):
    monkeypatch.setattr(ratelimit, "DEMO_RATE_PER_HOUR", 2)
    monkeypatch.setattr(ratelimit, "DEMO_DAILY_CAP", 100)
    check("1.1.1.1")
    check("1.1.1.1")
    check("2.2.2.2")
    with pytest.raises(RateLimited):
        check("1.1.1.1")


def test_window_slides(monkeypatch):
    monkeypatch.setattr(ratelimit, "DEMO_RATE_PER_HOUR", 2)
    monkeypatch.setattr(ratelimit, "HOUR_SECONDS", 0)
    for _ in range(5):
        check("1.2.3.4")


def test_byok_tier_is_looser_and_does_not_share_the_owner_bucket(monkeypatch):
    monkeypatch.setattr(ratelimit, "DEMO_RATE_PER_HOUR", 1)
    monkeypatch.setattr(ratelimit, "DEMO_DAILY_CAP", 100)
    monkeypatch.setattr(ratelimit, "DEMO_BYOK_RATE_PER_HOUR", 3)
    monkeypatch.setattr(ratelimit, "DEMO_BYOK_DAILY_CAP", 100)
    check("5.5.5.5", "owner")
    with pytest.raises(RateLimited):
        check("5.5.5.5", "owner")
    for _ in range(3):
        check("5.5.5.5", "byok")
    with pytest.raises(RateLimited) as exc:
        check("5.5.5.5", "byok")
    assert exc.value.scope == "hourly"
    assert exc.value.limit == 3
    assert "20" not in str(exc.value)
    assert "3 runs per IP per hour" in str(exc.value)


def test_daily_cap_is_global(monkeypatch):
    monkeypatch.setattr(ratelimit, "DEMO_RATE_PER_HOUR", 100)
    monkeypatch.setattr(ratelimit, "DEMO_DAILY_CAP", 3)
    check("1.1.1.1")
    check("2.2.2.2")
    check("3.3.3.3")
    with pytest.raises(RateLimited) as exc:
        check("4.4.4.4")
    assert exc.value.scope == "daily"


def test_client_id_prefers_forwarded_header():
    class Req:
        headers = {"x-forwarded-for": "203.0.113.9, 70.41.3.18"}
        client = type("C", (), {"host": "10.0.0.1"})()

    assert client_id_from(Req()) == "203.0.113.9"

    class Direct:
        headers: dict = {}
        client = type("C", (), {"host": "10.0.0.1"})()

    assert client_id_from(Direct()) == "10.0.0.1"


def test_upstash_request_shape(monkeypatch):
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://demo.upstash.io/")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "test-token")
    seen = {}

    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return [{"result": 1}, {"result": 1}, {"result": 1}, {"result": 1}]

    def post(url, json=None, headers=None, timeout=None):
        seen["url"] = url
        seen["headers"] = headers
        seen["json"] = json
        seen["timeout"] = timeout
        return Resp()

    monkeypatch.setattr(ratelimit.httpx, "post", post)
    check("10.0.0.8")
    assert seen["url"] == "https://demo.upstash.io/pipeline"
    assert seen["headers"]["Authorization"] == "Bearer test-token"
    assert seen["json"][0] == ["INCR", "crm-hygiene:day:" + __import__("time").strftime("%Y-%m-%d")]
    assert seen["json"][2][0] == "INCR"
    assert "10.0.0.8" in seen["json"][2][1]


def test_upstash_daily_cap(monkeypatch):
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://demo.upstash.io")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "test-token")
    monkeypatch.setattr(ratelimit, "DEMO_DAILY_CAP", 2)
    monkeypatch.setattr(ratelimit, "_upstash_pipeline", lambda commands: [3, 1, 1, 1])
    with pytest.raises(RateLimited) as exc:
        check("1.2.3.4")
    assert exc.value.scope == "daily"


def test_upstash_failure_falls_back_to_memory(monkeypatch):
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://demo.upstash.io")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "test-token")
    monkeypatch.setattr(ratelimit, "DEMO_RATE_PER_HOUR", 1)
    monkeypatch.setattr(ratelimit, "DEMO_DAILY_CAP", 100)

    def boom(commands):
        raise RuntimeError("down")

    monkeypatch.setattr(ratelimit, "_upstash_pipeline", boom)
    check("9.9.9.9")
    with pytest.raises(RateLimited) as exc:
        check("9.9.9.9")
    assert exc.value.scope == "hourly"
