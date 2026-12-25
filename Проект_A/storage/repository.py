from common.http_client import ApiClient


class CuratorRepository:
    """Адаптер хранения Проекта A: работа исключительно через HTTP API сервера (V2)."""

    def __init__(self, base_url: str = "http://127.0.0.1:8080"):
        self.client = ApiClient(profile="CUR-01", base_url=base_url)

    def get_catalog(self) -> list[dict]:
        return self.client.send_api("GET", "/api/v1/catalog").get("items", [])

    def list_cases(self, status: str | None = None) -> list[dict]:
        query = f"?status={status}" if status else ""
        return self.client.send_api("GET", f"/api/v1/cases{query}").get("items", [])

    def submit_case(
        self,
        title: str,
        screening_date_iso: str,
        items: list[dict],
        hall_id: int = 1,
        command_id: str | None = None,
    ) -> dict:
        payload = {
            "commandId": command_id or self.client.new_command_id(),
            "title": title,
            "screeningDate": screening_date_iso,
            "hallId": hall_id,
            "items": items,
        }
        return self.client.send_api("POST", "/api/v1/cases", payload)

    def get_case_history(self, case_id: str) -> list[dict]:
        return self.client.send_api("GET", f"/api/v1/cases/{case_id}/history").get("events", [])
