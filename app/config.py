import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = Path(os.getenv("STATE_DIR", ROOT / ".state"))
FIXTURES_DIR = ROOT / "fixtures"
AUDIT_LOG_PATH = Path(os.getenv("AUDIT_LOG_PATH", STATE_DIR / "audit_log.jsonl"))

MOCK = os.getenv("MOCK", "false").strip().lower() in {"1", "true", "yes"}
HUBSPOT_TOKEN = os.getenv("HUBSPOT_TOKEN", "")
SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
# Public Swagger/ReDoc/OpenAPI stay off on the deployed demo unless this is set.
ENABLE_API_DOCS = os.getenv("ENABLE_API_DOCS", "").strip().lower() in {"1", "true", "yes"}
HUBSPOT_BASE_URL = os.getenv("HUBSPOT_BASE_URL", "https://api.hubapi.com")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "20"))
