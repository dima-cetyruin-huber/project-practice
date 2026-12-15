import json
import sqlite3
from datetime import datetime
from typing import List, Optional, Tuple
from core import SessionSlot, ScheduleCalculator, ConcurrencyError, OverlapError

DEFAULT_DB_FILE = "cinema_b.db"


class Database:
    def __init__(self, db_path: str = DEFAULT_DB_FILE):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self.conn.execute("PRAGMA journal_mode = WAL;")
        self.init_schema()
        self.seed_demo_data()

    def init_schema(self):
        with self.conn:
            self.conn.executescript("""
                CREATE TABLE IF NOT EXISTS halls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS movies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL UNIQUE,
                    duration_min INTEGER NOT NULL CHECK (duration_min > 0)
                );
                CREATE TABLE IF NOT EXISTS requests_a (
                    request_no TEXT PRIMARY KEY,
                    hall_id INTEGER NOT NULL REFERENCES halls(id),
                    program_date TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    cleanup_min INTEGER NOT NULL,
                    movie_ids_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'NEW',
                    return_reason TEXT
                );
                CREATE TABLE IF NOT EXISTS programs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE,
                    hall_id INTEGER NOT NULL REFERENCES halls(id),
                    program_date TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    status TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    source_request_no TEXT,
                    day_summary_json TEXT
                );
                CREATE TABLE IF NOT EXISTS program_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    program_id INTEGER NOT NULL REFERENCES programs(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    movie_id INTEGER NOT NULL REFERENCES movies(id),
                    duration_min INTEGER NOT NULL,
                    cleanup_min INTEGER NOT NULL,
                    start_at TEXT NOT NULL,
                    end_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    program_id INTEGER NOT NULL,
                    program_code TEXT NOT NULL,
                    action TEXT NOT NULL,
                    basis TEXT NOT NULL,
                    details TEXT,
                    snapshot_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_programs_hall_status ON programs(hall_id, status);
                CREATE INDEX IF NOT EXISTS idx_items_program_time ON program_items(program_id, start_at, end_at);
                CREATE INDEX IF NOT EXISTS idx_audit_program ON audit_log(program_id);
            """)

    def seed_demo_data(self):
        if self.conn.execute("SELECT 1 FROM halls LIMIT 1").fetchone():
            return
        with self.conn:
            self.conn.executemany("INSERT INTO halls (name) VALUES (?)", [("Зал 1 (IMAX)",), ("Зал 2 (Малый)",)])
            self.conn.executemany(
                "INSERT INTO movies (title, duration_min) VALUES (?, ?)",
                [
                    ("Дюна: Часть вторая", 166),
                    ("Интерстеллар", 169),
                    ("Начало", 148),
                    ("Бегущий по лезвию 2049", 164),
                ],
            )
            self.conn.execute("""
                INSERT INTO requests_a (request_no, hall_id, program_date, start_time, cleanup_min, movie_ids_json, status)
                VALUES (?, ?, ?, ?, ?, ?, 'NEW')
            """, ("REQ-101", 1, "2026-12-15", "22:30", 20, json.dumps([1, 3])))

    def get_halls(self) -> List[sqlite3.Row]:
        return self.conn.execute("SELECT id, name FROM halls ORDER BY id").fetchall()

    def get_movies(self) -> List[sqlite3.Row]:
        return self.conn.execute("SELECT id, title, duration_min FROM movies ORDER BY id").fetchall()

    def get_request_a(self, request_no: str) -> Optional[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM requests_a WHERE request_no = ?", (request_no.strip(),)).fetchone()

    def return_request_a(self, request_no: str, reason: str):
        with self.conn:
            self.conn.execute(
                "UPDATE requests_a SET status = 'RETURNED', return_reason = ? WHERE request_no = ?",
                (reason, request_no),
            )

    def find_overlaps(
        self,
        hall_id: int,
        candidate_items: List[SessionSlot],
        exclude_program_id: Optional[int] = None,
    ) -> List[dict]:
        if not candidate_items:
            return []

        sql = """
            SELECT p.code, p.program_date, pi.start_at, pi.end_at, m.title
            FROM program_items pi
            JOIN programs p ON p.id = pi.program_id
            JOIN movies m ON m.id = pi.movie_id
            WHERE p.hall_id = ?
              AND p.status = 'PUBLISHED'
              AND pi.start_at < ?
              AND pi.end_at > ?
        """
        params: list = [hall_id, candidate_items[-1].end_at, candidate_items[0].start_at]
        if exclude_program_id is not None:
            sql += " AND p.id != ?"
            params.append(exclude_program_id)

        overlapping_rows = self.conn.execute(sql, params).fetchall()
        conflicts = []
        for cand in candidate_items:
            for ex in overlapping_rows:
                if cand.start_at < ex["end_at"] and cand.end_at > ex["start_at"]:
                    conflicts.append({
                        "candidate": f"{cand.movie_title} ({cand.start_at} – {cand.end_at})",
                        "existing_code": ex["code"],
                        "existing_date": ex["program_date"],
                        "existing_session": f"{ex['title']} ({ex['start_at']} – {ex['end_at']})",
                    })
        return conflicts

    def _write_audit(self, cur: sqlite3.Cursor, program_id: int, code: str, action: str, basis: str, details: str):
        prog = cur.execute("SELECT * FROM programs WHERE id = ?", (program_id,)).fetchone()
        items = cur.execute("""
            SELECT pi.*, m.title AS movie_title
            FROM program_items pi
            JOIN movies m ON m.id = pi.movie_id
            WHERE pi.program_id = ?
            ORDER BY pi.position
        """, (program_id,)).fetchall()

        snapshot = {"program": dict(prog), "items": [dict(i) for i in items]}
        cur.execute("""
            INSERT INTO audit_log (program_id, program_code, action, basis, details, snapshot_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            program_id, code, action, basis, details,
            json.dumps(snapshot, ensure_ascii=False, indent=2),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ))

    def _save_program_in_tx(
        self,
        cur: sqlite3.Cursor,
        program_id: Optional[int],
        expected_version: Optional[int],
        hall_id: int,
        program_date: str,
        start_time: str,
        items: List[SessionSlot],
        publish: bool,
        basis: str,
        source_request_no: Optional[str] = None,
    ) -> int:
        calc_items, day_summary = ScheduleCalculator.calculate(program_date, start_time, items)

        if publish:
            conflicts = self.find_overlaps(hall_id, calc_items, exclude_program_id=program_id)
            if conflicts:
                msg = "\n".join(
                    f"• Конфликт с {c['existing_code']} ({c['existing_date']}): {c['existing_session']} мешает {c['candidate']}"
                    for c in conflicts
                )
                raise OverlapError(msg)

        new_status = "PUBLISHED" if publish else "DRAFT"

        if program_id is None:
            next_num = cur.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM programs").fetchone()[0]
            code = f"PRG-{next_num:04d}"
            cur.execute("""
                INSERT INTO programs (code, hall_id, program_date, start_time, status, version, source_request_no, day_summary_json)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """, (code, hall_id, program_date, start_time, new_status, source_request_no, json.dumps(day_summary)))
            program_id = cur.lastrowid
            action = "Опубликовано" if publish else "Создан черновик"
        else:
            current_row = cur.execute("SELECT code, version, status FROM programs WHERE id = ?", (program_id,)).fetchone()
            if not current_row:
                raise ConcurrencyError("Запись была удалена другим пользователем.")
            if expected_version is not None and current_row["version"] != expected_version:
                raise ConcurrencyError(
                    f"Расхождение версий: вы редактировали v{expected_version}, в БД уже v{current_row['version']} ({current_row['status']})."
                )
            code = current_row["code"]
            cur.execute("""
                UPDATE programs
                SET hall_id = ?, program_date = ?, start_time = ?, status = ?, version = version + 1, day_summary_json = ?
                WHERE id = ?
            """, (hall_id, program_date, start_time, new_status, json.dumps(day_summary), program_id))
            cur.execute("DELETE FROM program_items WHERE program_id = ?", (program_id,))
            action = "Изменено и опубликовано" if publish else "Обновлён черновик"

        cur.executemany("""
            INSERT INTO program_items (program_id, position, movie_id, duration_min, cleanup_min, start_at, end_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, [
            (program_id, it.position, it.movie_id, it.duration_min, it.cleanup_min, it.start_at, it.end_at)
            for it in calc_items
        ])

        if source_request_no:
            cur.execute("UPDATE requests_a SET status = 'ACCEPTED' WHERE request_no = ?", (source_request_no,))

        self._write_audit(
            cur, program_id, code, action, basis,
            f"Сеансов: {len(calc_items)}, правило: {day_summary['rule_version']}, суток: {day_summary['days_passed']}"
        )
        return program_id

    def save_program(self, **kwargs) -> int:
        with self.conn:
            return self._save_program_in_tx(self.conn.cursor(), **kwargs)

    def cancel_program(self, program_id: int, expected_version: int, reason: str):
        with self.conn:
            cur = self.conn.cursor()
            row = cur.execute("SELECT code, version FROM programs WHERE id = ?", (program_id,)).fetchone()
            if not row:
                raise ConcurrencyError("Программа не найдена.")
            if row["version"] != expected_version:
                raise ConcurrencyError(f"Состояние изменилось (ожидалась v{expected_version}, в БД v{row['version']}).")
            cur.execute("UPDATE programs SET status = 'CANCELLED', version = version + 1 WHERE id = ?", (program_id,))
            self._write_audit(cur, program_id, row["code"], "Отмена программы", f"Отмена: {reason}", "Слот освобождён")

    def get_programs(self, hall_id: Optional[int] = None, prog_date: str = "", movie_id: Optional[int] = None) -> List[sqlite3.Row]:
        conditions, params = [], []
        if hall_id is not None:
            conditions.append("p.hall_id = ?")
            params.append(hall_id)
        if prog_date.strip():
            conditions.append("p.program_date = ?")
            params.append(prog_date.strip())
        if movie_id is not None:
            conditions.append("EXISTS (SELECT 1 FROM program_items pi WHERE pi.program_id = p.id AND pi.movie_id = ?)")
            params.append(movie_id)

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = f"""
            SELECT p.*, h.name AS hall_name
            FROM programs p
            JOIN halls h ON h.id = p.hall_id
            {where_clause}
            ORDER BY p.program_date DESC, p.id DESC
        """
        return self.conn.execute(sql, params).fetchall()

    def get_program_details(self, program_id: int) -> Tuple[Optional[sqlite3.Row], List[sqlite3.Row]]:
        prog = self.conn.execute(
            "SELECT p.*, h.name AS hall_name FROM programs p JOIN halls h ON h.id = p.hall_id WHERE p.id = ?",
            (program_id,),
        ).fetchone()
        if not prog:
            return None, []
        items = self.conn.execute("""
            SELECT pi.*, m.title AS movie_title
            FROM program_items pi JOIN movies m ON m.id = pi.movie_id
            WHERE pi.program_id = ?
            ORDER BY pi.position
        """, (program_id,)).fetchall()
        return prog, items

    def preview_copy_dates(self, source_program_id: int, target_dates: List[str]) -> Tuple[List[str], List[dict]]:
        prog, items = self.get_program_details(source_program_id)
        if not prog:
            return [], []

        base_items = [
            SessionSlot(i["position"], i["movie_id"], i["movie_title"], i["duration_min"], i["cleanup_min"])
            for i in items
        ]
        valid_dates, conflicts_report = [], []

        for d_str in target_dates:
            calc_items, _ = ScheduleCalculator.calculate(d_str, prog["start_time"], base_items)
            overlaps = self.find_overlaps(prog["hall_id"], calc_items)
            if overlaps:
                conflicts_report.extend(
                    {"target_date": d_str, "blocking_session": f"{ov['existing_code']} | {ov['existing_session']}"}
                    for ov in overlaps
                )
            else:
                valid_dates.append(d_str)
        return valid_dates, conflicts_report

    def execute_copy_dates(self, source_program_id: int, target_dates: List[str]):
        prog, items = self.get_program_details(source_program_id)
        base_items = [
            SessionSlot(i["position"], i["movie_id"], i["movie_title"], i["duration_min"], i["cleanup_min"])
            for i in items
        ]
        with self.conn:
            cur = self.conn.cursor()
            for d_str in target_dates:
                self._save_program_in_tx(
                    cur=cur,
                    program_id=None,
                    expected_version=None,
                    hall_id=prog["hall_id"],
                    program_date=d_str,
                    start_time=prog["start_time"],
                    items=base_items,
                    publish=True,
                    basis=f"Копирование из {prog['code']} (Ф-02)",
                )

    def get_audit_history(self, program_id: Optional[int] = None) -> List[sqlite3.Row]:
        if program_id is not None:
            return self.conn.execute("SELECT * FROM audit_log WHERE program_id = ? ORDER BY id ASC", (program_id,)).fetchall()
        return self.conn.execute("SELECT * FROM audit_log ORDER BY id DESC").fetchall()
