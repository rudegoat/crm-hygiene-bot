"""Rate limits for live demo runs.

Owner tier (a valid demo access key, which spends the owner's HubSpot quota):
5 runs per IP per hour, and 40 runs per day across every visitor.
Override with DEMO_RATE_PER_HOUR and DEMO_DAILY_CAP.

Own-key tier (the visitor's request does not use the owner's HubSpot token):
20 runs per IP per hour, and 200 runs per day. Override with
DEMO_BYOK_RATE_PER_HOUR and DEMO_BYOK_DAILY_CAP. The two tiers do not share
counters.

When UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN are both set, the
counters live in Upstash Redis so they are shared across serverless instances.
Otherwise the counters are in memory on this process. On Vercel that means
each instance has its own tally, and the real ceiling is (limit x live
instances). That still stops a tight loop against one instance. It is not a
global guarantee until Upstash is configured.

The hourly bucket trusts the first X-Forwarded-For hop, which is what Vercel
sets. A client that can reach the function directly can spoof that header.
"""
import logging
import os
import re
import time
from collections import defaultdict, deque
from threading import Lock

import httpx

log = logging.getLogger(__name__)


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


DEMO_RATE_PER_HOUR = _positive_int("DEMO_RATE_PER_HOUR", 5)
DEMO_DAILY_CAP = _positive_int("DEMO_DAILY_CAP", 40)
DEMO_BYOK_RATE_PER_HOUR = _positive_int("DEMO_BYOK_RATE_PER_HOUR", 20)
DEMO_BYOK_DAILY_CAP = _positive_int("DEMO_BYOK_DAILY_CAP", 200)
HOUR_SECONDS = 3600

_ip_hits: dict[tuple[str, str], deque] = defaultdict(deque)
_daily_count = {"owner": 0, "byok": 0}
_day_stamp = [time.strftime("%Y-%m-%d")]
_lock = Lock()


def _limits(tier: str) -> tuple[int, int]:
    if tier == "byok":
        return DEMO_BYOK_RATE_PER_HOUR, DEMO_BYOK_DAILY_CAP
    return DEMO_RATE_PER_HOUR, DEMO_DAILY_CAP


class RateLimited(Exception):
    def __init__(self, retry_after: int, scope: str, limit: int):
        self.retry_after = max(int(retry_after), 1)
        self.scope = scope
        self.limit = limit
        if scope == "daily":
            message = (
                f"Too many live runs. This demo is rate limited (daily) to "
                f"{limit} runs per day across all visitors. "
                f"Try again in {self.retry_after}s."
            )
        else:
            message = (
                f"Too many live runs. This demo is rate limited (hourly) to "
                f"{limit} runs per IP per hour. "
                f"Try again in {self.retry_after}s."
            )
        super().__init__(message)


def reset() -> None:
    """Clear in-memory counters. Tests use this; it does not touch Upstash."""
    with _lock:
        _ip_hits.clear()
        _daily_count["owner"] = 0
        _daily_count["byok"] = 0
        _day_stamp[0] = time.strftime("%Y-%m-%d")


def _upstash_configured() -> bool:
    return bool(os.getenv("UPSTASH_REDIS_REST_URL", "").strip()
                and os.getenv("UPSTASH_REDIS_REST_TOKEN", "").strip())


def _upstash_pipeline(commands: list) -> list:
    base = os.environ["UPSTASH_REDIS_REST_URL"].rstrip("/")
    token = os.environ["UPSTASH_REDIS_REST_TOKEN"]
    resp = httpx.post(
        f"{base}/pipeline",
        json=commands,
        headers={"Authorization": f"Bearer {token}"},
        timeout=4.0,
    )
    resp.raise_for_status()
    body = resp.json()
    if not isinstance(body, list) or len(body) != len(commands):
        raise RuntimeError("unexpected upstash response")
    out = []
    for item in body:
        if not isinstance(item, dict) or item.get("error"):
            raise RuntimeError("upstash command failed")
        out.append(item.get("result"))
    return out


def _safe_id(client_id: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._:-]", "_", client_id or "")[:64]
    return cleaned or "unknown"


def _check_upstash(client_id: str, tier: str) -> None:
    limit, cap = _limits(tier)
    today = time.strftime("%Y-%m-%d")
    bucket = int(time.time() // max(HOUR_SECONDS, 1))
    prefix = "crm-hygiene" if tier != "byok" else "crm-hygiene:byok"
    day_key = f"{prefix}:day:{today}"
    hour_key = f"{prefix}:hour:{_safe_id(client_id)}:{bucket}"
    day_count, _, hour_count, _ = _upstash_pipeline([
        ["INCR", day_key],
        ["EXPIRE", day_key, "172800"],
        ["INCR", hour_key],
        ["EXPIRE", hour_key, str(max(HOUR_SECONDS * 2, 7200))],
    ])
    if int(day_count) > cap:
        raise RateLimited(3600, "daily", cap)
    if int(hour_count) > limit:
        raise RateLimited(HOUR_SECONDS, "hourly", limit)


def _check_memory(client_id: str, tier: str) -> None:
    limit, cap = _limits(tier)
    now = time.time()
    today = time.strftime("%Y-%m-%d")
    with _lock:
        if today != _day_stamp[0]:
            _day_stamp[0] = today
            _daily_count["owner"] = 0
            _daily_count["byok"] = 0
            _ip_hits.clear()

        if _daily_count[tier] >= cap:
            raise RateLimited(3600, "daily", cap)

        window = _ip_hits[(tier, client_id)]
        while window and now - window[0] >= HOUR_SECONDS:
            window.popleft()
        if len(window) >= limit:
            retry = int(HOUR_SECONDS - (now - window[0])) + 1
            raise RateLimited(max(retry, 1), "hourly", limit)

        window.append(now)
        _daily_count[tier] += 1


def check(client_id: str, tier: str = "owner") -> None:
    """Raise RateLimited if this caller is over the hourly or daily ceiling.

    `tier` is "owner" for a demo access key, or "byok" when the request does
    not use the owner's HubSpot token. Unknown values use the owner caps.
    """
    if tier not in {"owner", "byok"}:
        tier = "owner"
    if _upstash_configured():
        try:
            _check_upstash(client_id, tier)
            return
        except RateLimited:
            raise
        except Exception as exc:
            # Do not log the exception text. HTTP errors can echo the request.
            log.warning("Upstash rate limit failed (%s); using in-memory counters",
                        type(exc).__name__)
    _check_memory(client_id, tier)


def client_id_from(request) -> str:
    """Prefer the real client IP behind Vercel's proxy."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return getattr(getattr(request, "client", None), "host", "") or "unknown"
