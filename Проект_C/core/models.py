from dataclasses import dataclass
from datetime import datetime

DB_PATH = "cinema_module_c.db"
ISO_FMT = "%Y-%m-%d %H:%M"
ACTOR_CODE = "ATT-01"  # Профиль: Дежурный зала


@dataclass(slots=True)
class ScreeningSlot:
    slot_id: int
    sheet_id: str
    hall_name: str
    film_code: str
    film_title: str
    copy_code: str
    plan_start: datetime
    plan_end: datetime
    status: str  # PLANNED, RUNNING
    internal_note: str
