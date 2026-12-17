from typing import List

from .models import ISO_FMT, ScreeningSlot


class ConsoleEngine:
    """Формирование пользовательского ответа для куратора A (V1)."""

    @staticmethod
    def build_public_payload_for_a(
        sheet_id: str,
        sheet_status: str,
        slots: List[ScreeningSlot],
    ) -> dict:
        """
        Формирует ответ для A после подтверждения в B.
        Исключает internal_note и служебные коды персонала (ATT-01).
        """
        schedule_view = [
            {
                "hall": s.hall_name,
                "film": s.film_title,
                "start": s.plan_start.strftime(ISO_FMT),
                "end": s.plan_end.strftime(ISO_FMT),
                "status": s.status,
            }
            for s in slots
        ]
        return {
            "sheet_id": sheet_id,
            "status": sheet_status,
            "confirmed_schedule": schedule_view,
        }