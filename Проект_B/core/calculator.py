from datetime import datetime, time, timedelta
from typing import List, Optional, Sequence, Tuple
from .models import SessionSlot, F04Result

DT_FMT = "%Y-%m-%d %H:%M"
DATE_FMT = "%Y-%m-%d"
MINUTES_IN_DAY = 1440
RULE_VERSION = "V1"


def _parse_hhmm(value: str) -> Optional[int]:
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        return None
    hh_str, mm_str = value[:2], value[3:]
    if not (hh_str.isdigit() and mm_str.isdigit()):
        return None
    hh, mm = int(hh_str), int(mm_str)
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return hh * 60 + mm


def calculate_f04(start_time: str, durations: Sequence[int]) -> F04Result:
    """Ф-04 (V1): Чистый алгоритм расчёта окончания и числа пройденных полуночей."""
    start_minutes = _parse_hhmm(start_time)
    if start_minutes is None:
        return F04Result(
            is_success=False,
            rule_version=RULE_VERSION,
            error_type="FORMAT_ERROR",
            reject_reason="неверный формат времени старта (ожидается ЧЧ:ММ)",
        )

    if not isinstance(durations, Sequence) or isinstance(durations, (str, bytes)) or len(durations) == 0:
        return F04Result(
            is_success=False,
            rule_version=RULE_VERSION,
            error_type="FORMAT_ERROR",
            reject_reason="список длительностей не должен быть пустым",
        )

    total_duration = 0
    for item in durations:
        if isinstance(item, bool) or not isinstance(item, int):
            return F04Result(
                is_success=False,
                rule_version=RULE_VERSION,
                error_type="FORMAT_ERROR",
                reject_reason="длительность должна быть целым числом",
            )
        if item <= 0:
            return F04Result(
                is_success=False,
                rule_version=RULE_VERSION,
                error_type="BUSINESS_REJECT",
                reject_reason="неверная длительность",
            )
        total_duration += item

    end_total_minutes = start_minutes + total_duration
    days_passed = end_total_minutes // MINUTES_IN_DAY
    minute_of_day = end_total_minutes % MINUTES_IN_DAY

    end_time_str = f"{minute_of_day // 60:02d}:{minute_of_day % 60:02d}"
    return F04Result(
        is_success=True,
        rule_version=RULE_VERSION,
        end_time=end_time_str,
        days_passed=days_passed,
    )


class ScheduleCalculator:
    """Ф-03: Расчёт границ каждого сеанса и итоговой отметки дня с привязкой к датам."""

    @staticmethod
    def calculate(program_date_str: str, start_time_str: str, items: List[SessionSlot]) -> Tuple[List[SessionSlot], dict]:
        # Валидация через единое ядро Ф-04
        durations = [it.duration_min + it.cleanup_min for it in items]
        f04_res = calculate_f04(start_time_str, durations)
        if not f04_res.is_success:
            raise ValueError(f04_res.reject_reason)

        base_date = datetime.strptime(program_date_str, DATE_FMT).date()
        hour, minute = map(int, start_time_str.split(":"))
        current_dt = datetime.combine(base_date, time(hour, minute))

        calculated_items = []
        for idx, item in enumerate(items, start=1):
            end_dt = current_dt + timedelta(minutes=item.duration_min + item.cleanup_min)
            calculated_items.append(SessionSlot(
                position=idx,
                movie_id=item.movie_id,
                movie_title=item.movie_title,
                duration_min=item.duration_min,
                cleanup_min=item.cleanup_min,
                start_at=current_dt.strftime(DT_FMT),
                end_at=end_dt.strftime(DT_FMT),
            ))
            current_dt = end_dt

        day_summary = {
            "program_date": program_date_str,
            "first_start": calculated_items[0].start_at if calculated_items else None,
            "last_end": calculated_items[-1].end_at if calculated_items else None,
            "end_time_hhmm": f04_res.end_time,
            "days_passed": f04_res.days_passed,
            "rule_version": f04_res.rule_version,
            "total_sessions": len(calculated_items),
            "crosses_midnight": (f04_res.days_passed or 0) > 0,
        }
        return calculated_items, day_summary
