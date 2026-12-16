import json
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from core.calculator import build_api_payload
from core.models import ACADEMIC_YEAR, FilmItem, VariantDraft

DEFAULT_DB_PATH = "cinema_project_a.db"


class StorageA:
    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")
        if db_path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL;")
            self.conn.execute("PRAGMA synchronous = NORMAL;")
        self._init_schema()
        self._seed_reference_data()

    def close(self):
        self.conn.close()

    def _init_schema(self):
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS staff_codes (
                code TEXT PRIMARY KEY,
                role_name TEXT NOT NULL,
                display_label TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS halls (
                hall_code TEXT PRIMARY KEY,
                hall_name TEXT NOT NULL,
                seats INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS films_catalog (
                film_code TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                duration_min INTEGER NOT NULL,
                copy_code TEXT NOT NULL,
                copy_status TEXT NOT NULL DEFAULT 'FREE',
                busy_until TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS published_schedule_b (
                schedule_id TEXT PRIMARY KEY,
                hall_code TEXT NOT NULL,
                title TEXT NOT NULL,
                start_iso TEXT NOT NULL,
                end_iso TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS curator_cases (
                case_id TEXT PRIMARY KEY,
                curator_code TEXT NOT NULL,
                status TEXT NOT NULL,
                current_rev INTEGER NOT NULL DEFAULT 0,
                b_comment TEXT DEFAULT '',
                b_proposed_start_iso TEXT DEFAULT '',
                c_decision TEXT DEFAULT '',
                last_content_sig TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS case_revisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT NOT NULL,
                rev INTEGER NOT NULL,
                idempotency_key TEXT UNIQUE NOT NULL,
                hall_code TEXT NOT NULL,
                start_iso TEXT NOT NULL,
                deadline_iso TEXT NOT NULL,
                end_iso TEXT NOT NULL,
                midnights_crossed INTEGER NOT NULL,
                items_json TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status_at_send TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (case_id) REFERENCES curator_cases(case_id)
            );

            CREATE INDEX IF NOT EXISTS idx_revisions_case_rev
                ON case_revisions(case_id, rev DESC);
            CREATE INDEX IF NOT EXISTS idx_pub_hall_start
                ON published_schedule_b(hall_code, start_iso);
            """
        )

    def _seed_reference_data(self):
        with self.conn:
            cur = self.conn.cursor()
            cur.executemany(
                "INSERT OR IGNORE INTO staff_codes VALUES (?, ?, ?)",
                [
                    ("CUR-01", "Куратор программы", "CUR-01 (Куратор показа)"),
                    ("ADM-02", "Диспетчер зала B", "ADM-02 (Планировщик B)"),
                    ("DIR-01", "Утверждающий C", "DIR-01 (Решения C)"),
                ],
            )
            cur.executemany(
                "INSERT OR IGNORE INTO halls VALUES (?, ?, ?)",
                [
                    ("Зал 1", "Большой зал №1", 240),
                    ("Зал 2", "Камерный зал №2", 95),
                ],
            )
            cur.executemany(
                "INSERT OR IGNORE INTO films_catalog VALUES (?, ?, ?, ?, ?, ?)",
                [
                    ("F1", "Ночной экспресс (короткий метр)", 30, "CP-101", "FREE", ""),
                    ("F2", "Полуночный маяк", 35, "CP-102", "FREE", ""),
                    ("F3", "Хроники северного ветра", 85, "CP-103", "FREE", ""),
                    ("F4", "Тень на плёнке (ретроспектива)", 50, "CP-104", "BUSY", "2026-05-01T21:00"),
                    ("F5", "Город без сна", 40, "CP-105", "FREE", ""),
                ],
            )
            cur.executemany(
                "INSERT OR IGNORE INTO published_schedule_b VALUES (?, ?, ?, ?, ?)",
                [
                    ("PUB-B-01", "Зал 1", "Утренний спецпоказ", "2026-05-02T00:30", "2026-05-02T02:10"),
                    ("PUB-B-02", "Зал 2", "Классика фестиваля", "2026-05-01T20:00", "2026-05-01T22:15"),
                ],
            )
            cur.execute("SELECT 1 FROM curator_cases LIMIT 1")
            if cur.fetchone() is None:
                now_iso = datetime.now().isoformat(timespec="seconds")
                cur.execute(
                    "INSERT INTO curator_cases VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        "CASE-2026-001",
                        "CUR-01",
                        "RETURNED",
                        1,
                        "B (ADM-02): Окончание выходит за предел 00:15 и конфликтует с PUB-B-01 (00:30). Сократите программу или сдвиньте старт.",
                        "2026-05-01T22:30",
                        "C (DIR-01): Ожидает исправленную редакцию",
                        "INITIAL-SEED-SIG",
                        now_iso,
                    ),
                )
                rev1_items = [
                    {"order": 1, "film_code": "F1", "title": "Ночной экспресс (короткий метр)", "duration_min": 30, "copy_code": "CP-101"},
                    {"order": 2, "film_code": "F3", "title": "Хроники северного ветра", "duration_min": 85, "copy_code": "CP-103"},
                ]
                payload = {
                    "case_id": "CASE-2026-001",
                    "revision": 1,
                    "sender_code": "CUR-01",
                    "recipient_system": "PROJECT_B",
                    "hall_code": "Зал 1",
                    "start_datetime": "2026-05-01T23:00",
                    "deadline_datetime": "2026-05-02T00:15",
                    "items": rev1_items,
                }
                cur.execute(
                    """INSERT INTO case_revisions
                    (case_id, rev, idempotency_key, hall_code, start_iso, deadline_iso, end_iso,
                     midnights_crossed, items_json, payload_json, status_at_send, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        "CASE-2026-001",
                        1,
                        "SEED-KEY-CASE-2026-001-R1",
                        "Зал 1",
                        "2026-05-01T23:00",
                        "2026-05-02T00:15",
                        "2026-05-02T01:10",
                        1,
                        json.dumps(rev1_items, ensure_ascii=False),
                        json.dumps(payload, ensure_ascii=False),
                        "SENT_TO_B",
                        now_iso,
                    ),
                )

    def get_catalog_dict(self) -> Dict[str, FilmItem]:
        rows = self.conn.execute("SELECT * FROM films_catalog ORDER BY film_code").fetchall()
        return {
            r["film_code"]: FilmItem(
                film_code=r["film_code"],
                title=r["title"],
                duration_min=r["duration_min"],
                copy_code=r["copy_code"],
                copy_status=r["copy_status"],
                busy_until=r["busy_until"] or "",
            )
            for r in rows
        }

    def list_cases(self) -> List[str]:
        return [r["case_id"] for r in self.conn.execute("SELECT case_id FROM curator_cases ORDER BY case_id")]

    def get_case(self, case_id: str) -> Optional[dict]:
        row = self.conn.execute("SELECT * FROM curator_cases WHERE case_id = ?", (case_id,)).fetchone()
        return dict(row) if row else None

    def get_revisions(self, case_id: str) -> List[dict]:
        rows = self.conn.execute(
            "SELECT * FROM case_revisions WHERE case_id = ? ORDER BY rev DESC", (case_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def create_new_case(self, curator_code: str) -> str:
        with self.conn:
            n = self.conn.execute("SELECT COUNT(*) FROM curator_cases").fetchone()[0] + 1
            new_id = f"CASE-{ACADEMIC_YEAR}-{n:03d}"
            now_iso = datetime.now().isoformat(timespec="seconds")
            self.conn.execute(
                "INSERT INTO curator_cases VALUES (?, ?, 'DRAFT', 0, '', '', '', '', ?)",
                (new_id, curator_code, now_iso),
            )
            return new_id

    def update_case_status(self, case_id: str, status: str, **extra_fields):
        now_iso = datetime.now().isoformat(timespec="seconds")
        sets = ["status = ?", "updated_at = ?"]
        vals = [status, now_iso]
        for k, v in extra_fields.items():
            sets.append(f"{k} = ?")
            vals.append(v)
        vals.append(case_id)
        with self.conn:
            self.conn.execute(f"UPDATE curator_cases SET {', '.join(sets)} WHERE case_id = ?", vals)

    def find_next_published_b(self, hall_code: str, after_dt: datetime) -> str:
        """Индексный SQL-поиск ближайшего опубликованного показа в B (O(log N))."""
        threshold_iso = (after_dt - timedelta(hours=2)).isoformat(timespec="minutes")
        row = self.conn.execute(
            """SELECT schedule_id, title, start_iso
               FROM published_schedule_b
               WHERE hall_code = ? AND start_iso >= ?
               ORDER BY start_iso ASC LIMIT 1""",
            (hall_code, threshold_iso),
        ).fetchone()
        if row:
            pub_start = datetime.fromisoformat(row["start_iso"])
            return f"{row['schedule_id']} ({row['title']}) старт {pub_start.strftime('%d.%m %H:%M')}"
        return "Нет ближайших показов в B"

    def send_variant_idempotent(
        self,
        case_id: str,
        sender_code: str,
        variant: VariantDraft,
        catalog: Dict[str, FilmItem],
    ) -> Tuple[bool, int, str]:
        if not variant.film_codes:
            raise ValueError("Нельзя отправить пустую подборку фильмов.")

        content_sig = variant.content_signature(case_id)

        with self.conn:
            cur = self.conn.cursor()
            case_row = cur.execute("SELECT * FROM curator_cases WHERE case_id = ?", (case_id,)).fetchone()
            if not case_row:
                raise ValueError(f"Дело {case_id} не найдено.")

            if case_row["status"] == "SENT_TO_B" and case_row["last_content_sig"] == content_sig:
                last_rev = cur.execute(
                    "SELECT rev, idempotency_key FROM case_revisions WHERE case_id = ? ORDER BY rev DESC LIMIT 1",
                    (case_id,),
                ).fetchone()
                return False, last_rev["rev"], last_rev["idempotency_key"]

            next_rev = int(case_row["current_rev"]) + 1
            payload, idem_key, end_dt, midnights = build_api_payload(
                case_id=case_id,
                revision=next_rev,
                sender_code=sender_code,
                variant=variant,
                catalog=catalog,
            )
            now_iso = datetime.now().isoformat(timespec="seconds")

            cur.execute(
                """INSERT INTO case_revisions
                (case_id, rev, idempotency_key, hall_code, start_iso, deadline_iso, end_iso,
                 midnights_crossed, items_json, payload_json, status_at_send, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    case_id,
                    next_rev,
                    idem_key,
                    variant.hall_code,
                    variant.start_dt.isoformat(timespec="minutes"),
                    variant.deadline_dt.isoformat(timespec="minutes"),
                    end_dt.isoformat(timespec="minutes"),
                    midnights,
                    json.dumps(payload["items"], ensure_ascii=False),
                    json.dumps(payload, ensure_ascii=False),
                    "SENT_TO_B",
                    now_iso,
                ),
            )
            cur.execute(
                """UPDATE curator_cases
                   SET status = 'SENT_TO_B',
                       current_rev = ?,
                       b_comment = '',
                       last_content_sig = ?,
                       updated_at = ?
                   WHERE case_id = ?""",
                (next_rev, content_sig, now_iso, case_id),
            )
            return True, next_rev, idem_key
