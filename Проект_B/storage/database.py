from common.http_client import ApiClient


class PlannerDatabase:
    """Адаптер хранения Проекта B: работа с единой БД сервера через REST API (V2)."""

    def __init__(self, profile: str = "EDIT-01", base_url: str = "http://127.0.0.1:8080"):
        self.client = ApiClient(profile=profile, base_url=base_url)

    def set_profile(self, profile: str) -> None:
        self.client.profile = profile

    def get_catalog(self) -> list[dict]:
        return self.client.send_api("GET", "/api/v1/catalog").get("items", [])

    def list_cases(self, status: str | None = None) -> list[dict]:
        query = f"?status={status}" if status else ""
        return self.client.send_api("GET", f"/api/v1/cases{query}").get("items", [])

    def review_case(
        self,
        case_id: str,
        expected_version: int,
        decision: str,
        reason: str = "",
        command_id: str | None = None,
    ) -> dict:
        payload = {
            "commandId": command_id or self.client.new_command_id(),
            "expectedVersion": expected_version,
            "decision": decision,  # APPROVE | RETURN | REJECT
            "reason": reason,
        }
        return self.client.send_api("POST", f"/api/v1/cases/{case_id}/review", payload)

    def import_schedule(self, items: list[dict]) -> dict:
        return self.client.send_api("POST", "/api/v1/import", {"items": items})

    def get_audit_page(self, limit: int = 25, offset: int = 0) -> dict:
        return self.client.send_api("GET", f"/api/v1/audit?limit={limit}&offset={offset}")
