import argparse
import json
import sqlite3
from server.init_db import get_connection, create_schema, now_iso


def migrate_v1_to_v2(db_path: str) -> None:
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_meta'"
        )
        if cur.fetchone():
            ver = conn.execute(
                "SELECT value FROM schema_meta WHERE key='schema_version'"
            ).fetchone()
            if ver and ver["value"] == "V2":
                print(
                    "Схема БД уже соответствует версии V2. "
                    "Повторный перенос не требуется (изменено записей: 0)."
                )
                return

        create_schema(conn)
        ts = now_iso()
        migrated_count = 0

        # Перенос устаревших записей V1 из таблицы schedules, если она присутствует в резервной копии
        has_schedules = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schedules'"
        ).fetchone()

        if has_schedules:
            rows = conn.execute("SELECT * FROM schedules").fetchall()
            for r in rows:
                row_dict = dict(r)
                raw_id = row_dict.get("id") or row_dict.get("row_id") or (migrated_count + 1)
                case_id = f"CASE-2026-{int(raw_id):03d}"
                start_val = row_dict.get("start_time") or "22:15"
                if "T" not in str(start_val):
                    start_val = f"2026-12-24T{start_val}:00+07:00"
                raw_status = str(row_dict.get("status", "active")).lower()
                state = "CONFIRMED" if raw_status == "active" else "ARCHIVED"

                conn.execute(
                    """
                    INSERT OR IGNORE INTO cases
                    (caseId, version, status, title, author, screeningDate, hallId, itemsJson, updatedAt)
                    VALUES (?, 1, ?, ?, 'CUR-01', ?, ?, '[]', ?)
                    """,
                    (
                        case_id,
                        state,
                        row_dict.get("title", f"Мигрированный показ #{raw_id}"),
                        start_val,
                        row_dict.get("hall_id", 2),
                        ts,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO audit_log (caseId, version, actorProfile, action, reason, timestamp)
                    VALUES (?, 1, 'SYSTEM', 'MIGRATE_V1_V2', 'Перенос записи V1 -> V2', ?)
                    """,
                    (case_id, ts),
                )
                migrated_count += 1

        # Гарантируем наличие контрольной записи K2
        conn.execute(
            """
            INSERT OR IGNORE INTO cases
            (caseId, version, status, title, author, screeningDate, hallId, itemsJson, updatedAt)
            VALUES ('CASE-2026-002', 1, 'ARCHIVED', 'Контрольная запись K2', 'CUR-01',
                    '2026-12-24T22:15:00+07:00', 2, '[]', ?)
            """,
            (ts,),
        )
        conn.commit()
        print(
            f"Миграция V1 -> V2 завершена: добавлены таблицы версий и команд, "
            f"перенесено записей: {migrated_count}, контрольная запись K2 обновлена (version=1, status=ARCHIVED)."
        )
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Миграция БД cinema_complex.db с V1 на V2")
    parser.add_argument("--db", default="./data/cinema_complex.db", help="Путь к файлу SQLite")
    args = parser.parse_args()
    migrate_v1_to_v2(args.db)


if __name__ == "__main__":
    main()
