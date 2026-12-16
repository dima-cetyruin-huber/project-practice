import hashlib
import json
from datetime import datetime, timedelta
from typing import Dict, List, Tuple

from .models import ACADEMIC_YEAR, DEFAULT_GAP_MIN, FilmItem, VariantDraft

_DATE_FORMATS = ("%d.%m %H:%M", "%d.%m.%Y %H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M")


def parse_short_dt(text: str, year: int = ACADEMIC_YEAR) -> datetime:
    """Преобразует дату без года ('01.05 23:00') или полную ISO-дату в datetime учебного года."""
    clean = text.strip()
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(clean, fmt)
            return dt.replace(year=year) if fmt == "%d.%m %H:%M" else dt
        except ValueError:
            continue
    raise ValueError(
        f"Неверный формат даты/времени: '{text}'. Ожидается ДД.ММ ЧЧ:ММ (например, 01.05 23:00)"
    )


def compute_program_timeline(
    start_dt: datetime,
    film_codes: List[str],
    catalog: Dict[str, FilmItem],
    gap_min: int = DEFAULT_GAP_MIN,
) -> Tuple[List[dict], datetime, int]:
    """Рассчитывает хронологию показа фильмов с техническими паузами и числом полуночей."""
    blocks: List[dict] = []
    cursor = start_dt
    gap_delta = timedelta(minutes=gap_min)

    for idx, code in enumerate(film_codes, start=1):
        film = catalog.get(code)
        if not film:
            continue
        f_end = cursor + timedelta(minutes=film.duration_min)
        blocks.append(
            {
                "order": idx,
                "film_code": film.film_code,
                "title": film.title,
                "duration_min": film.duration_min,
                "copy_code": film.copy_code,
                "start": cursor,
                "end": f_end,
            }
        )
        cursor = f_end + gap_delta

    end_dt = blocks[-1]["end"] if blocks else start_dt
    midnights = max(0, (end_dt.date() - start_dt.date()).days)
    return blocks, end_dt, midnights


def build_api_payload(
    case_id: str,
    revision: int,
    sender_code: str,
    variant: VariantDraft,
    catalog: Dict[str, FilmItem],
    gap_min: int = DEFAULT_GAP_MIN,
) -> Tuple[dict, str, datetime, int]:
    """Формирует контракт передачи в B (Ф-12, Ф-13): полные ISO-даты и массив объектов."""
    blocks, end_dt, midnights = compute_program_timeline(
        variant.start_dt, variant.film_codes, catalog, gap_min=gap_min
    )
    items_array = [
        {
            "order": b["order"],
            "film_code": b["film_code"],
            "title": b["title"],
            "duration_min": b["duration_min"],
            "copy_code": b["copy_code"],
            "planned_start": b["start"].isoformat(timespec="minutes"),
            "planned_end": b["end"].isoformat(timespec="minutes"),
        }
        for b in blocks
    ]
    payload = {
        "case_id": case_id,
        "revision": revision,
        "sender_code": sender_code,
        "recipient_system": "PROJECT_B",
        "hall_code": variant.hall_code,
        "start_datetime": variant.start_dt.isoformat(timespec="minutes"),
        "deadline_datetime": variant.deadline_dt.isoformat(timespec="minutes"),
        "calculated_end_datetime": end_dt.isoformat(timespec="minutes"),
        "midnights_crossed": midnights,
        "items": items_array,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:10]
    idem_key = f"{case_id}-R{revision}-{digest}"
    return payload, idem_key, end_dt, midnights


def compute_revision_diff(prev_rev_row: dict, current_variant: VariantDraft) -> List[Tuple[str, str, str, bool]]:
    """Сравнивает поля текущей подготовки с предыдущей отправленной редакцией (Ф-13)."""
    prev_items = [x["film_code"] for x in json.loads(prev_rev_row["items_json"])]
    comparisons = (
        ("Зал", prev_rev_row["hall_code"], current_variant.hall_code),
        ("Дата старта", prev_rev_row["start_iso"], current_variant.start_dt.isoformat(timespec="minutes")),
        ("Предельное время", prev_rev_row["deadline_iso"], current_variant.deadline_dt.isoformat(timespec="minutes")),
        ("Порядок фильмов", str(prev_items), str(current_variant.film_codes)),
    )
    return [(label, old_v, new_v, old_v != new_v) for label, old_v, new_v in comparisons]
