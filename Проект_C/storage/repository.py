import json
import sqlite3
from datetime import datetime
from typing import List

from core.engine import ConsoleEngine
from core.models import ACTOR_CODE, DB_PATH, ISO_FMT, ScreeningSlot


class HallStorage:
    def __init__(self, db_path: str = DB_PATH, seed_demo: bool = True):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self._init_schema()
        if seed_demo:
            self._seed_demo_data()

    def close(self):
        self.conn.close()

    def _init_schema(self):
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS shift_sheets (
            sheet_id TEXT PRIMARY KEY,
            source_b_key TEXT NOT NULL,
            base_version INTEGER NOT NULL,
            shift_date TEXT NOT NULL,
            status TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS screening_slots (
            slot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            sheet_id TEXT NOT NULL,
            hall_name TEXT NOT NULL,
            film_code TEXT NOT NULL,
            film_title TEXT NOT NULL,
            copy_code TEXT NOT NULL,
            plan_start TEXT NOT NULL,
            plan_end TEXT NOT NULL,
            status TEXT NOT NULL,
            internal_note TEXT DEFAULT '',
            FOREIGN KEY(sheet_id) REFERENCES shift_sheets(sheet_id)
        );

        CREATE TABLE IF NOT EXISTS api_outbox_b (
            decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
            object_key TEXT NOT NULL,
            base_version INTEGER NOT NULL,
            author_code TEXT NOT NULL,
            decision_type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            b_confirmed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS api_inbox_a (
            msg_id INTEGER PRIMARY KEY AUTOINCREMENT,
            object_key TEXT NOT NULL,
            public_payload_json TEXT NOT NULL,
            delivered_at TEXT NOT NULL
        );
        """)
        self.conn.commit()

    def _seed_demo_data(self):
        cur = self.conn.execute("SELECT COUNT(*) FROM shift_sheets")
        if cur.fetchone()[0] > 0:
            return

        # Ф-14: Одна публикация B создаёт одну сменную ведомость
        self.conn.execute(
            "INSERT INTO shift_sheets VALUES (?, ?, ?, ?, ?)",
            ("SHT-2026-0501", "PUB-B-88", 1, "2026-05-01", "RECEIVED_FROM_B"),
        )

        slots = [
            ("SHT-2026-0501", "Зал 1", "F1", "Солярис (4K реставрация)", "COPY-F1",
             "2026-05-01 21:00", "2026-05-01 22:45", "RUNNING",
             "Проверить уровень звука в 4 канале"),
            ("SHT-2026-0501", "Зал 1", "F2", "Зеркало", "COPY-F2",
             "2026-05-01 23:00", "2026-05-02 00:45", "PLANNED",
             "Ночной сеанс, переход через полночь"),
            ("SHT-2026-0501", "Зал 2", "F3", "Сталкер", "COPY-F3",
             "2026-05-01 20:30", "2026-05-01 22:50", "RUNNING",
             "Идёт штатно"),
            ("SHT-2026-0501", "Зал 2", "F1", "Солярис (4K реставрация)", "COPY-F1",
             "2026-05-01 23:00", "2026-05-02 00:45", "PLANNED",
             "Перенос жёсткого диска COPY-F1 из Зала 1"),
        ]
        self.conn.executemany(
            """INSERT INTO screening_slots
               (sheet_id, hall_name, film_code, film_title, copy_code,
                plan_start, plan_end, status, internal_note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            slots,
        )
        self.conn.commit()

    def get_sheet_meta(self, sheet_id: str) -> dict:
        row = self.conn.execute(
            "SELECT * FROM shift_sheets WHERE sheet_id = ?", (sheet_id,)
        ).fetchone()
        if not row:
            raise ValueError(f"Ведомость {sheet_id} не найдена")
        return dict(row)

    def get_slots(self, sheet_id: str) -> List[ScreeningSlot]:
        rows = self.conn.execute(
            "SELECT * FROM screening_slots WHERE sheet_id = ? ORDER BY plan_start, hall_name",
            (sheet_id,),
        ).fetchall()
        return [
            ScreeningSlot(
                slot_id=r["slot_id"],
                sheet_id=r["sheet_id"],
                hall_name=r["hall_name"],
                film_code=r["film_code"],
                film_title=r["film_title"],
                copy_code=r["copy_code"],
                plan_start=datetime.strptime(r["plan_start"], ISO_FMT),
                plan_end=datetime.strptime(r["plan_end"], ISO_FMT),
                status=r["status"],
                internal_note=r["internal_note"] or "",
            )
            for r in rows
        ]

    def accept_sheet_v1(self, sheet_id: str) -> int:
        """
        V1: Выполняет операцию дежурного зала — меняет состояние ведомости на IN_WORK,
        сохраняет решение C через API с ключом объекта, версией основания и автором,
        а после подтверждения B передаёт очищенный ответ в A.
        """
        meta = self.get_sheet_meta(sheet_id)
        slots = self.get_slots(sheet_id)

        self.conn.execute(
            "UPDATE shift_sheets SET status = 'IN_WORK' WHERE sheet_id = ?",
            (sheet_id,),
        )

        payload = {
            "action": "SHIFT_SHEET_ACCEPTED",
            "new_status": "IN_WORK",
            "slots_count": len(slots),
        }
        now_str = datetime.now().strftime(ISO_FMT)

        cur = self.conn.execute(
            """INSERT INTO api_outbox_b
               (object_key, base_version, author_code, decision_type, payload_json, b_confirmed, created_at)
               VALUES (?, ?, ?, ?, ?, 1, ?)""",
            (
                sheet_id,
                meta["base_version"],
                ACTOR_CODE,
                "ACCEPT_SHEET_V1",
                json.dumps(payload, ensure_ascii=False),
                now_str,
            ),
        )
        decision_id = cur.lastrowid

        public_a = ConsoleEngine.build_public_payload_for_a(sheet_id, "IN_WORK", slots)
        self.conn.execute(
            """INSERT INTO api_inbox_a (object_key, public_payload_json, delivered_at)
               VALUES (?, ?, ?)""",
            (
                sheet_id,
                json.dumps(public_a, ensure_ascii=False, indent=2),
                now_str,
            ),
        )
        self.conn.commit()
        return decision_id

    def get_outbox_b(self) -> List[dict]:
        rows = self.conn.execute("SELECT * FROM api_outbox_b ORDER BY decision_id DESC").fetchall()
        return [dict(r) for r in rows]

    def get_inbox_a(self) -> List[dict]:
        rows = self.conn.execute("SELECT * FROM api_inbox_a ORDER BY msg_id DESC").fetchall()
        return [dict(r) for r in rows]
