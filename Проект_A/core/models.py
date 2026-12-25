from dataclasses import dataclass, field
from datetime import datetime
from typing import List

ACADEMIC_YEAR = 2026
DEFAULT_GAP_MIN = 15


@dataclass(slots=True)
class FilmItem:
    film_code: str
    title: str
    duration_min: int
    copy_code: str
    copy_status: str  # FREE / BUSY
    busy_until: str = ""


@dataclass(slots=True)
class VariantDraft:
    name: str
    hall_code: str
    start_dt: datetime
    deadline_dt: datetime
    film_codes: List[str] = field(default_factory=list)

    def content_signature(self, case_id: str) -> str:
        """Каноническая сигнатура состава заявки для проверки идемпотентности (Ф-13)."""
        return (
            f"{case_id}|{self.hall_code}|"
            f"{self.start_dt.isoformat(timespec='minutes')}|"
            f"{self.deadline_dt.isoformat(timespec='minutes')}|"
            f"{','.join(self.film_codes)}"
        )
