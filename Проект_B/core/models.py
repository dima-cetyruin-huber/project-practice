from dataclasses import dataclass
from typing import Optional


@dataclass(slots=True)
class SessionSlot:
    position: int
    movie_id: int
    movie_title: str
    duration_min: int
    cleanup_min: int
    start_at: str = ""
    end_at: str = ""


@dataclass(frozen=True)
class F04Result:
    is_success: bool
    rule_version: str = "V1"
    end_time: Optional[str] = None
    days_passed: Optional[int] = None
    error_type: Optional[str] = None       # FORMAT_ERROR | BUSINESS_REJECT
    reject_reason: Optional[str] = None


class ConcurrencyError(Exception):
    """Ф-03: Состояние записи изменилось до подтверждения."""


class OverlapError(Exception):
    """Ф-01 / Ф-02: Пересечение сеансов в одном зале."""
