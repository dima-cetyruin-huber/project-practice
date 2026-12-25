import argparse
import json
import os
import sqlite3
from datetime import datetime, timezone, timedelta

TZ_BARNAUL = timezone(timedelta(hours=7))


def now_iso() -> str:
    return datetime.now(TZ_BARNAUL).isoformat(timespec="seconds")


def get_connection(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS schema_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS catalog (
            filmCode TEXT PRIMARY KEY,
            filmTitle TEXT NOT NULL,
            durationMin INTEGER NOT NULL,
            hallName TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cases (
            caseId TEXT PRIMARY KEY,
            version INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            screeningDate TEXT NOT NULL,
            hallId INTEGER DEFAULT 1,
            itemsJson TEXT NOT NULL DEFAULT '[]',
            sanitizedSummary TEXT DEFAULT '',
            updatedAt TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS case_items (
            itemId INTEGER PRIMARY KEY AUTOINCREMENT,
            caseId TEXT NOT NULL,
            filmCode TEXT NOT NULL,
            filmTitle TEXT NOT NULL,
            durationMin INTEGER NOT NULL,
            FOREIGN KEY (caseId) REFERENCES cases(caseId) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS revisions (
            revisionId INTEGER PRIMARY KEY AUTOINCREMENT,
            caseId TEXT NOT NULL,
            version INTEGER NOT NULL,
            payloadJson TEXT NOT NULL,
            sanitizedSummary TEXT DEFAULT '',
            createdBy TEXT NOT NULL,
            createdAt TEXT NOT NULL,
            FOREIGN KEY (caseId) REFERENCES cases(caseId) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            eventId INTEGER PRIMARY KEY AUTOINCREMENT,
            caseId TEXT NOT NULL,
            version INTEGER NOT NULL,
            actorProfile TEXT NOT NULL,
            action TEXT NOT NULL,
            reason TEXT DEFAULT '',
            timestamp TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS processed_commands (
            commandId TEXT PRIMARY KEY,
            caseId TEXT NOT NULL,
            responseJson TEXT NOT NULL,
            createdAt TEXT NOT NULL
        );
        """
    )
    conn.execute(
        "INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('schema_version', 'V2')"
    )


def seed_database(conn: sqlite3.Connection, seed_path: str | None) -> tuple[int, bool]:
    catalog_count = 0
    k2_loaded = False
    ts = now_iso()

    if seed_path and os.path.exists(seed_path):
        with open(seed_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        for item in data.get("catalog", []):
            conn.execute(
                """
                INSERT OR REPLACE INTO catalog (filmCode, filmTitle, durationMin, hallName)
                VALUES (?, ?, ?, ?)
                """,
                (item["filmCode"], item["filmTitle"], item["durationMin"], item["hallName"]),
            )
            catalog_count += 1

        for case in data.get("cases", []):
            cid = case["caseId"]
            items = case.get("items", [])
            conn.execute(
                """
                INSERT OR REPLACE INTO cases
                (caseId, version, status, title, author, screeningDate, hallId, itemsJson, sanitizedSummary, updatedAt)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    case.get("version", 1),
                    case.get("status", "SUBMITTED"),
                    case.get("title", "Учебная заявка"),
                    case.get("author", "CUR-01"),
                    case.get("screeningDate", ts),
                    case.get("hallId", 1),
                    json.dumps(items, ensure_ascii=False),
                    case.get("sanitizedSummary", ""),
                    ts,
                ),
            )
            conn.execute("DELETE FROM case_items WHERE caseId = ?", (cid,))
            for it in items:
                conn.execute(
                    """
                    INSERT INTO case_items (caseId, filmCode, filmTitle, durationMin)
                    VALUES (?, ?, ?, ?)
                    """,
                    (cid, it["filmCode"], it["filmTitle"], it["durationMin"]),
                )
            conn.execute(
                """
                INSERT INTO revisions (caseId, version, payloadJson, sanitizedSummary, createdBy, createdAt)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    case.get("version", 1),
                    json.dumps(case, ensure_ascii=False),
                    case.get("sanitizedSummary", ""),
                    case.get("author", "CUR-01"),
                    ts,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_log (caseId, version, actorProfile, action, reason, timestamp)
                VALUES (?, ?, ?, 'SEED_INIT', 'Инициализация стенда V2', ?)
                """,
                (cid, case.get("version", 1), case.get("author", "CUR-01"), ts),
            )
            if cid == "CASE-2026-002":
                k2_loaded = True

    conn.commit()
    return catalog_count, k2_loaded


def init_db(db_path: str, seed_path: str | None = None) -> None:
    conn = get_connection(db_path)
    try:
        create_schema(conn)
        cat_count, k2_ok = seed_database(conn, seed_path)
        k2_msg = ", контрольная запись K2 загружена" if k2_ok else ""
        print(f"[INFO] БД инициализирована (схема V2, записей справочников: {cat_count}{k2_msg}).")
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Инициализация БД cinema_complex.db (V2)")
    parser.add_argument("--db", default="./data/cinema_complex.db", help="Путь к файлу SQLite")
    parser.add_argument("--seed", default="./data/seed.json", help="Путь к JSON начальных данных")
    args = parser.parse_args()
    init_db(args.db, args.seed)


if __name__ == "__main__":
    main()
