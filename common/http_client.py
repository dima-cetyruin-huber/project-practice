import json
import os
import urllib.error
import urllib.request
import uuid


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, payload: dict | None = None):
        super().__init__(f"[{status_code}] {code}: {message}")
        self.status_code = status_code
        self.code = code
        self.message = message
        self.payload = payload or {}


class ApiClient:
    def __init__(self, profile: str, base_url: str | None = None, timeout: float = 3.0):
        self.profile = profile
        self.base_url = (base_url or os.environ.get("CINEMA_API_URL") or "http://127.0.0.1:8080").rstrip("/")
        self.timeout = timeout
        self.is_online = False

    @staticmethod
    def new_command_id() -> str:
        return str(uuid.uuid4())

    def send_api(self, method: str, path: str, body: dict | None = None) -> dict:
        url = f"{self.base_url}{path}"
        headers = {
            "X-Profile": self.profile,
            "Accept": "application/json",
        }
        data = None
        if body is not None:
            if method.upper() == "POST" and "commandId" not in body:
                body = {**body, "commandId": self.new_command_id()}
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        req = urllib.request.Request(url=url, data=data, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                self.is_online = True
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            self.is_online = True
            raw_err = exc.read().decode("utf-8", errors="replace")
            try:
                err_data = json.loads(raw_err)
            except json.JSONDecodeError:
                err_data = {"error": "HTTP_ERROR", "message": raw_err}
            raise ApiError(
                status_code=exc.code,
                code=err_data.get("error", "HTTP_ERROR"),
                message=err_data.get("message", str(exc)),
                payload=err_data,
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            self.is_online = False
            raise ApiError(
                status_code=0,
                code="CONNECTION_LOST",
                message="Нет связи с сервером (127.0.0.1:8080)",
            ) from exc
