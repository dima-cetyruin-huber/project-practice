import json
import sqlite3
from typing import List, Optional, Tuple
from core import SessionSlot, ScheduleCalculator, OverlapError

DEFAULT_DB_FILE = "cinema_b.db"

class Database:
    def __init__(self, db_path: str = DEFAULT_DB_FILE):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")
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
                    source_request_no TEXT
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
                CREATE INDEX IF NOT EXISTS idx_programs_hall_status ON programs(hall_id, status);
                CREATE INDEX IF NOT EXISTS idx_items_program_time ON program_items(program_id, start_at, end_at);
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
        """Ф-01: Проверка пересечений сеансов одного зала за полночь."""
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

    def save_program(
        self,
        program_id: Optional[int],
        hall_id: int,
        program_date: str,
        start_time: str,
        items: List[SessionSlot],
        publish: bool,
        source_request_no: Optional[str] = None,
    ) -> int:
        calc_items, _ = ScheduleCalculator.calculate(program_date, start_time, items)

        if publish:
            conflicts = self.find_overlaps(hall_id, calc_items, exclude_program_id=program_id)
            if conflicts:
                msg = "\n".join(
                    f"• Конфликт с {c['existing_code']} ({c['existing_date']}): {c['existing_session']} мешает {c['candidate']}"
                    for c in conflicts
                )
                raise OverlapError(msg)

        new_status = "PUBLISHED" if publish else "DRAFT"

        with self.conn:
            cur = self.conn.cursor()
            if program_id is None:
                next_num = cur.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM programs").fetchone()[0]
                code = f"PRG-{next_num:04d}"
                cur.execute("""
                    INSERT INTO programs (code, hall_id, program_date, start_time, status, source_request_no)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (code, hall_id, program_date, start_time, new_status, source_request_no))
                program_id = cur.lastrowid
            else:
                cur.execute("""
                    UPDATE programs
                    SET hall_id = ?, program_date = ?, start_time = ?, status = ?
                    WHERE id = ?
                """, (hall_id, program_date, start_time, new_status, program_id))
                cur.execute("DELETE FROM program_items WHERE program_id = ?", (program_id,))

            cur.executemany("""
                INSERT INTO program_items (program_id, position, movie_id, duration_min, cleanup_min, start_at, end_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [
                (program_id, it.position, it.movie_id, it.duration_min, it.cleanup_min, it.start_at, it.end_at)
                for it in calc_items
            ])

            if source_request_no:
                cur.execute("UPDATE requests_a SET status = 'ACCEPTED' WHERE request_no = ?", (source_request_no,))

        return program_id

    def cancel_program(self, program_id: int):
        """Ф-01: Отмена программы освобождает весь занятый период."""
        with self.conn:
            self.conn.execute("UPDATE programs SET status = 'CANCELLED' WHERE id = ?", (program_id,))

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
