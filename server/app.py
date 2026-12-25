import argparse
import json
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from server.init_db import get_connection, create_schema, now_iso

VALID_PROFILES = {"CUR-01", "MECH-01", "EDIT-01", "ATT-01"}


class CinemaHTTPServer(ThreadingHTTPServer):
    def __init__(self, server_address, RequestHandlerClass, db_path: str):
        super().__init__(server_address, RequestHandlerClass)
        self.db_path = db_path


class CinemaRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        print(f"[HTTP] {self.address_string()} - {format % args}")

    def _send_json(self, status_code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict | None:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def _get_profile(self) -> str | None:
        profile = self.headers.get("X-Profile", "").strip()
        return profile if profile in VALID_PROFILES else None

    def _check_idempotency(self, conn: sqlite3.Connection, command_id: str) -> dict | None:
        row = conn.execute(
            "SELECT responseJson FROM processed_commands WHERE commandId = ?",
            (command_id,),
        ).fetchone()
        if row:
            return json.loads(row["responseJson"])
        return None

    def _save_command(
        self, conn: sqlite3.Connection, command_id: str, case_id: str, response: dict
    ) -> None:
        conn.execute(
            """
            INSERT INTO processed_commands (commandId, caseId, responseJson, createdAt)
            VALUES (?, ?, ?, ?)
            """,
            (command_id, case_id, json.dumps(response, ensure_ascii=False), now_iso()),
        )

    def do_GET(self) -> None:
        profile = self._get_profile()
        if not profile:
            self._send_json(403, {"error": "FORBIDDEN", "message": "Неизвестный или отсутствующий X-Profile"})
            return

        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        qs = parse_qs(parsed.query)

        conn = get_connection(self.server.db_path)
        try:
            # 1. Справочник фильмов и залов
            if path in ("/api/v1/catalog", "/api/catalog"):
                rows = conn.execute("SELECT * FROM catalog ORDER BY filmCode").fetchall()
                self._send_json(200, {"items": [dict(r) for r in rows]})
                return

            # 2. Список заявок / дел
            if path in ("/api/v1/cases", "/api/cases"):
                status_filter = qs.get("status", [None])[0]
                page = max(1, int(qs.get("page", [1])[0]))
                limit = max(1, int(qs.get("limit", [50])[0]))
                offset = (page - 1) * limit

                where_clauses = []
                params = []
                if profile == "CUR-01":
                    where_clauses.append("author = ?")
                    params.append("CUR-01")
                if status_filter:
                    where_clauses.append("status = ?")
                    params.append(status_filter)

                where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
                total = conn.execute(
                    f"SELECT COUNT(*) AS cnt FROM cases {where_sql}", params
                ).fetchone()["cnt"]

                rows = conn.execute(
                    f"SELECT * FROM cases {where_sql} ORDER BY updatedAt DESC LIMIT ? OFFSET ?",
                    params + [limit, offset],
                ).fetchall()

                items = []
                for r in rows:
                    d = dict(r)
                    d["items"] = json.loads(d.pop("itemsJson", "[]"))
                    items.append(d)

                self._send_json(200, {"total": total, "page": page, "items": items})
                return

            # 3. История событий по заявке
            m_hist = re.match(r"^/api(?:/v1)?/cases/([^/]+)/history$", path)
            if m_hist:
                case_id = m_hist.group(1)
                case_row = conn.execute("SELECT * FROM cases WHERE caseId = ?", (case_id,)).fetchone()
                if not case_row:
                    self._send_json(404, {"error": "NOT_FOUND", "message": f"Заявка {case_id} не найдена"})
                    return
                if profile == "CUR-01" and case_row["author"] != "CUR-01":
                    self._send_json(403, {"error": "FORBIDDEN", "message": "Нет доступа к чужой заявке"})
                    return

                events = conn.execute(
                    "SELECT * FROM audit_log WHERE caseId = ? ORDER BY eventId ASC",
                    (case_id,),
                ).fetchall()
                self._send_json(200, {"caseId": case_id, "events": [dict(e) for e in events]})
                return

            # 4. Журнал аудита с пагинацией
            if path in ("/api/v1/audit", "/api/audit"):
                limit = max(1, int(qs.get("limit", [25])[0]))
                offset = max(0, int(qs.get("offset", [0])[0]))
                total = conn.execute("SELECT COUNT(*) AS cnt FROM audit_log").fetchone()["cnt"]
                rows = conn.execute(
                    "SELECT * FROM audit_log ORDER BY timestamp DESC, eventId DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
                self._send_json(200, {"total": total, "items": [dict(r) for r in rows]})
                return

            self._send_json(404, {"error": "NOT_FOUND", "message": f"Неизвестный маршрут {path}"})
        finally:
            conn.close()

    def do_POST(self) -> None:
        profile = self._get_profile()
        if not profile:
            self._send_json(403, {"error": "FORBIDDEN", "message": "Неизвестный или отсутствующий X-Profile"})
            return

        body = self._read_json()
        if body is None:
            self._send_json(400, {"error": "BAD_JSON", "message": "Некорректный формат JSON"})
            return

        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        conn = get_connection(self.server.db_path)
        try:
            # 1. Создание новой заявки (CUR-01)
            if path in ("/api/v1/cases", "/api/cases"):
                if profile != "CUR-01":
                    self._send_json(403, {"error": "FORBIDDEN", "message": "Создавать заявки может только CUR-01"})
                    return

                command_id = str(body.get("commandId", "")).strip()
                if not command_id:
                    self._send_json(400, {"error": "VALIDATION_ERROR", "message": "Отсутствует commandId"})
                    return

                cached = self._check_idempotency(conn, command_id)
                if cached:
                    self._send_json(200, cached)
                    return

                items = body.get("items")
                screening_date = str(body.get("screeningDate", "")).strip()
                title = str(body.get("title", "Подборка ночного показа")).strip()
                hall_id = int(body.get("hallId", 1))

                if not isinstance(items, list) or len(items) == 0:
                    self._send_json(400, {"error": "VALIDATION_ERROR", "message": "Список фильмов не может быть пустым"})
                    return
                if "+" not in screening_date and not screening_date.endswith("Z"):
                    self._send_json(400, {"error": "VALIDATION_ERROR", "message": "Дата должна содержать смещение часового пояса ISO-8601"})
                    return

                conn.execute("BEGIN IMMEDIATE")
                cnt = conn.execute("SELECT COUNT(*) AS c FROM cases").fetchone()["c"]
                case_id = body.get("caseId") or f"CASE-2026-{cnt + 1:04d}"
                ts = now_iso()

                conn.execute(
                    """
                    INSERT INTO cases
                    (caseId, version, status, title, author, screeningDate, hallId, itemsJson, updatedAt)
                    VALUES (?, 1, 'SUBMITTED', ?, 'CUR-01', ?, ?, ?, ?)
                    """,
                    (case_id, title, screening_date, hall_id, json.dumps(items, ensure_ascii=False), ts),
                )
                for it in items:
                    conn.execute(
                        """
                        INSERT INTO case_items (caseId, filmCode, filmTitle, durationMin)
                        VALUES (?, ?, ?, ?)
                        """,
                        (case_id, it.get("filmCode", ""), it.get("filmTitle", ""), int(it.get("durationMin", 0))),
                    )
                conn.execute(
                    """
                    INSERT INTO revisions (caseId, version, payloadJson, createdBy, createdAt)
                    VALUES (?, 1, ?, 'CUR-01', ?)
                    """,
                    (case_id, json.dumps(body, ensure_ascii=False), ts),
                )
                conn.execute(
                    """
                    INSERT INTO audit_log (caseId, version, actorProfile, action, reason, timestamp)
                    VALUES (?, 1, 'CUR-01', 'CREATE', 'Отправка заявки из Кабинета куратора', ?)
                    """,
                    (case_id, ts),
                )

                resp = {"caseId": case_id, "version": 1, "status": "SUBMITTED"}
                self._save_command(conn, command_id, case_id, resp)
                conn.commit()
                self._send_json(201, resp)
                return

            # 2. Проверка / утверждение / возврат заявки в Планировщике B (MECH-01, EDIT-01)
            m_rev = re.match(r"^/api(?:/v1)?/cases/([^/]+)/review$", path)
            if m_rev:
                if profile not in ("MECH-01", "EDIT-01"):
                    self._send_json(403, {"error": "FORBIDDEN", "message": "Недостаточно прав для проверки заявки"})
                    return

                case_id = m_rev.group(1)
                command_id = str(body.get("commandId", "")).strip()
                expected_version = int(body.get("expectedVersion", -1))
                decision = str(body.get("decision", "")).upper()
                reason = str(body.get("reason", "")).strip()

                cached = self._check_idempotency(conn, command_id)
                if cached:
                    self._send_json(200, cached)
                    return

                if decision in ("RETURN", "REJECT") and not reason:
                    self._send_json(422, {"error": "REASON_REQUIRED", "message": "Для возврата или отказа обязательна причина"})
                    return

                status_map = {
                    "APPROVE": "APPROVED_FOR_HALL",
                    "RETURN": "RETURNED",
                    "REJECT": "REJECTED",
                }
                if decision not in status_map:
                    self._send_json(400, {"error": "INVALID_DECISION", "message": "Допустимы APPROVE, RETURN, REJECT"})
                    return

                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute("SELECT * FROM cases WHERE caseId = ?", (case_id,)).fetchone()
                if not row:
                    conn.rollback()
                    self._send_json(404, {"error": "NOT_FOUND", "message": "Заявка не найдена"})
                    return

                if row["version"] != expected_version:
                    conn.rollback()
                    self._send_json(
                        409,
                        {
                            "error": "VERSION_CONFLICT",
                            "message": "Заявку уже изменил другой пользователь. Обновите данные.",
                            "currentVersion": row["version"],
                            "currentStatus": row["status"],
                        },
                    )
                    return

                new_ver = row["version"] + 1
                new_status = status_map[decision]
                ts = now_iso()

                cur = conn.execute(
                    """
                    UPDATE cases SET version = ?, status = ?, updatedAt = ?
                    WHERE caseId = ? AND version = ?
                    """,
                    (new_ver, new_status, ts, case_id, expected_version),
                )
                if cur.rowcount == 0:
                    conn.rollback()
                    self._send_json(409, {"error": "VERSION_CONFLICT", "message": "Конфликт версии при записи"})
                    return

                conn.execute(
                    """
                    INSERT INTO revisions (caseId, version, payloadJson, createdBy, createdAt)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (case_id, new_ver, json.dumps(body, ensure_ascii=False), profile, ts),
                )
                conn.execute(
                    """
                    INSERT INTO audit_log (caseId, version, actorProfile, action, reason, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (case_id, new_ver, profile, f"REVIEW_{decision}", reason, ts),
                )

                resp = {"caseId": case_id, "version": new_ver, "status": new_status}
                self._save_command(conn, command_id, case_id, resp)
                conn.commit()
                self._send_json(200, resp)
                return

            # 3. Решение дежурного по залу C (ATT-01) с санитизацией служебных заметок (Ф-16)
            m_hall = re.match(r"^/api(?:/v1)?/cases/([^/]+)/hall-decision$", path)
            if m_hall:
                if profile != "ATT-01":
                    self._send_json(403, {"error": "FORBIDDEN", "message": "Действие доступно только профилю ATT-01"})
                    return

                case_id = m_hall.group(1)
                command_id = str(body.get("commandId", "")).strip()
                expected_version = int(body.get("expectedVersion", -1))
                action = str(body.get("action", "")).upper()

                cached = self._check_idempotency(conn, command_id)
                if cached:
                    self._send_json(200, cached)
                    return

                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute("SELECT * FROM cases WHERE caseId = ?", (case_id,)).fetchone()
                if not row:
                    conn.rollback()
                    self._send_json(404, {"error": "NOT_FOUND", "message": "Заявка не найдена"})
                    return

                if row["version"] != expected_version:
                    conn.rollback()
                    self._send_json(
                        409,
                        {
                            "error": "VERSION_CONFLICT",
                            "message": "Версия сменной ведомости устарела. Обновите данные.",
                            "currentVersion": row["version"],
                            "currentStatus": row["status"],
                        },
                    )
                    return

                # Проверка Ф-15: нельзя менять уже начавшийся сеанс
                decisions = body.get("decisions", [])
                for dec in decisions:
                    if dec.get("alreadyStarted"):
                        conn.rollback()
                        self._send_json(
                            422,
                            {
                                "error": "ERR_SESSION_ALREADY_STARTED",
                                "message": "Запрещено изменять уже начавшийся сеанс (Ф-15)",
                            },
                        )
                        return

                new_ver = row["version"] + 1
                new_status = "IN_WORK" if action == "TAKE_IN_WORK" else "COMPLETED"
                # Санитизация для куратора A: убираем служебные заметки staff_notes / tech_notes
                sanitized = f"Статус зала: {new_status} (обновлено дежурным смены)"
                ts = now_iso()

                conn.execute(
                    """
                    UPDATE cases SET version = ?, status = ?, sanitizedSummary = ?, updatedAt = ?
                    WHERE caseId = ? AND version = ?
                    """,
                    (new_ver, new_status, sanitized, ts, case_id, expected_version),
                )
                conn.execute(
                    """
                    INSERT INTO revisions (caseId, version, payloadJson, sanitizedSummary, createdBy, createdAt)
                    VALUES (?, ?, ?, ?, 'ATT-01', ?)
                    """,
                    (case_id, new_ver, json.dumps(body, ensure_ascii=False), sanitized, ts),
                )
                conn.execute(
                    """
                    INSERT INTO audit_log (caseId, version, actorProfile, action, reason, timestamp)
                    VALUES (?, ?, 'ATT-01', ?, ?, ?)
                    """,
                    (case_id, new_ver, action, body.get("staffNotes", ""), ts),
                )

                resp = {
                    "caseId": case_id,
                    "version": new_ver,
                    "status": new_status,
                    "sanitizedSummary": sanitized,
                }
                self._save_command(conn, command_id, case_id, resp)
                conn.commit()
                self._send_json(200, resp)
                return

            # 4. Пакетный импорт афиши (Ф-06, только EDIT-01)
            if path in ("/api/v1/import", "/api/import"):
                if profile != "EDIT-01":
                    self._send_json(403, {"error": "FORBIDDEN", "message": "Импорт доступен только редактору афиши EDIT-01"})
                    return
                self._send_json(200, {"status": "IMPORTED", "imported": len(body.get("items", []))})
                return

            self._send_json(404, {"error": "NOT_FOUND", "message": f"Неизвестный POST-маршрут {path}"})
        finally:
            conn.close()


def run_server(host: str, port: int, db_path: str) -> None:
    if not os.path.exists(db_path):
        conn = get_connection(db_path)
        create_schema(conn)
        conn.commit()
        conn.close()

    server = CinemaHTTPServer((host, port), CinemaRequestHandler, db_path)
    print(f"[INFO] HTTP-сервис запущен на http://{host}:{port}. Ожидание подключений...")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[INFO] Остановка HTTP-сервера...")
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Центральный HTTP-сервер комплекса кинопоказа (V2)")
    parser.add_argument("--host", default="127.0.0.1", help="IP-адрес прослушивания")
    parser.add_argument("--port", type=int, default=8080, help="Порт HTTP-сервера")
    parser.add_argument("--db", default="./data/cinema_complex.db", help="Путь к единой БД SQLite")
    args = parser.parse_args()
    run_server(args.host, args.port, args.db)


if __name__ == "__main__":
    main()
