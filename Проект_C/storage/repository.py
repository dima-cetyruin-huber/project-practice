from common.http_client import ApiClient


class HallConsoleRepository:
    """Адаптер хранения Проекта C: взаимодействие с сервером через REST API (V2)."""

    def __init__(self, base_url: str = "http://127.0.0.1:8080"):
        self.client = ApiClient(profile="ATT-01", base_url=base_url)

    def list_assigned_cases(self) -> list[dict]:
        all_cases = self.client.send_api("GET", "/api/v1/cases").get("items", [])
        return [c for c in all_cases if c.get("status") in ("APPROVED_FOR_HALL", "IN_WORK", "COMPLETED")]

    def take_in_work(
        self, case_id: str, expected_version: int, command_id: str | None = None
    ) -> dict:
        payload = {
            "commandId": command_id or self.client.new_command_id(),
            "expectedVersion": expected_version,
            "action": "TAKE_IN_WORK",
            "decisions": [],
        }
        return self.client.send_api("POST", f"/api/v1/cases/{case_id}/hall-decision", payload)

    def complete_hall_decision(
        self,
        case_id: str,
        expected_version: int,
        decisions: list[dict],
        staff_notes: str = "",
        command_id: str | None = None,
    ) -> dict:
        payload = {
            "commandId": command_id or self.client.new_command_id(),
            "expectedVersion": expected_version,
            "action": "COMPLETE",
            "decisions": decisions,
            "staffNotes": staff_notes,
        }
        return self.client.send_api("POST", f"/api/v1/cases/{case_id}/hall-decision", payload)
