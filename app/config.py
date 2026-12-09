import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = Path(os.getenv("STATE_DIR", ROOT / ".state"))
FIXTURES_DIR = ROOT / "fixtures"
AUDIT_LOG_PATH = Path(os.getenv("AUDIT_LOG_PATH", STATE_DIR / "audit_log.jsonl"))

def _flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes"}


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


MOCK = os.getenv("MOCK", "false").strip().lower() in {"1", "true", "yes"}
HUBSPOT_TOKEN = os.getenv("HUBSPOT_TOKEN", "")
SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
# Public Swagger/ReDoc/OpenAPI stay off on the deployed demo unless this is set.
ENABLE_API_DOCS = _flag("ENABLE_API_DOCS")
# HubSpot updates and Slack posts stay off unless this is explicitly true.
# A dry run with the flag unset still audits and reports; it does not post.
ENABLE_WRITES = _flag("ENABLE_WRITES")
HUBSPOT_BASE_URL = os.getenv("HUBSPOT_BASE_URL", "https://api.hubapi.com")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "20"))
# Web demo caps. The nightly CLI scan does not use these.
DEMO_MAX_RECORDS = _positive_int("DEMO_MAX_RECORDS", 500)
DEMO_MAX_BODY_BYTES = _positive_int("DEMO_MAX_BODY_BYTES", 8192)
