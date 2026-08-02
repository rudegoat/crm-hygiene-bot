"""HubSpot client for bulk hygiene work, plus a fixture-backed fake.

Real client paginates the full portal, PATCHes fixes, and uses HubSpot's
native merge endpoint so activity history is preserved. Transient errors
retry with backoff.
"""
import json
import logging

import httpx
from tenacity import (retry, retry_if_exception, stop_after_attempt,
                      wait_exponential)

from app import config

log = logging.getLogger(__name__)

CONTACT_PROPS = ["email", "firstname", "lastname", "jobtitle", "phone",
                 "country", "company"]
COMPANY_PROPS = ["name", "domain", "industry", "numberofemployees",
                 "country", "city", "description"]


def _retryable(exc: BaseException) -> bool:
    return (isinstance(exc, httpx.HTTPStatusError)
            and exc.response.status_code in {429, 500, 502, 503, 504}) \
        or isinstance(exc, (httpx.ConnectError, httpx.ReadTimeout))


class HubSpot:
    def __init__(self, token: str):
        self._client = httpx.Client(
            base_url=config.HUBSPOT_BASE_URL,
            headers={"Authorization": f"Bearer {token}"},
            timeout=config.HTTP_TIMEOUT,
        )

    @retry(retry=retry_if_exception(_retryable),
           wait=wait_exponential(multiplier=1, max=30),
           stop=stop_after_attempt(5), reraise=True)
    def _request(self, method: str, path: str, **kwargs) -> dict:
        resp = self._client.request(method, path, **kwargs)
        try:
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            exc.args = (f"{exc} | body: {resp.text[:200]}",)
            raise
        return resp.json() if resp.content else {}

    def _list_all(self, object_type: str, properties: list[str],
                  limit: int | None) -> list[dict]:
        records, after = [], None
        while True:
            params = {"limit": 100, "properties": ",".join(properties)}
            if after:
                params["after"] = after
            data = self._request("GET", f"/crm/v3/objects/{object_type}", params=params)
            for row in data.get("results", []):
                records.append({"id": row["id"], **{
                    k: (row["properties"].get(k) or "") for k in properties}})
                if limit and len(records) >= limit:
                    return records
            after = (data.get("paging", {}).get("next") or {}).get("after")
            if not after:
                return records

    def list_contacts(self, limit=None):
        return self._list_all("contacts", CONTACT_PROPS, limit)

    def list_companies(self, limit=None):
        return self._list_all("companies", COMPANY_PROPS, limit)

    def update(self, object_type: str, record_id: str, properties: dict) -> None:
        self._request("PATCH", f"/crm/v3/objects/{object_type}/{record_id}",
                      json={"properties": properties})

    def merge(self, object_type: str, primary_id: str, duplicate_id: str) -> None:
        self._request("POST", f"/crm/v3/objects/{object_type}/merge",
                      json={"primaryObjectId": primary_id,
                            "objectIdToMerge": duplicate_id})

    def create(self, object_type: str, properties: dict) -> str:
        data = self._request("POST", f"/crm/v3/objects/{object_type}",
                             json={"properties": properties})
        return data["id"]


class FakeHubSpot:
    """In-memory portal loaded from fixtures -- powers MOCK mode and CI."""

    def __init__(self, snapshot_path=None):
        path = snapshot_path or (config.FIXTURES_DIR / "crm_snapshot.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.contacts = {r["id"]: dict(r) for r in data["contacts"]}
        self.companies = {r["id"]: dict(r) for r in data["companies"]}
        self.merged: list[tuple[str, str, str]] = []
        self.updates: list[tuple[str, str, dict]] = []

    def list_contacts(self, limit=None):
        rows = list(self.contacts.values())
        return rows[:limit] if limit else rows

    def list_companies(self, limit=None):
        rows = list(self.companies.values())
        return rows[:limit] if limit else rows

    def update(self, object_type, record_id, properties):
        store = self.contacts if object_type == "contacts" else self.companies
        store[record_id].update(properties)
        self.updates.append((object_type, record_id, properties))

    def merge(self, object_type, primary_id, duplicate_id):
        store = self.contacts if object_type == "contacts" else self.companies
        primary, dupe = store[primary_id], store.pop(duplicate_id)
        for key, value in dupe.items():
            if key != "id" and not primary.get(key) and value:
                primary[key] = value
        self.merged.append((object_type, primary_id, duplicate_id))
