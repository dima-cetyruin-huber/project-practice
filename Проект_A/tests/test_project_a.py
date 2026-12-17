import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.calculator import build_api_payload, compute_program_timeline, parse_short_dt  # noqa: E402
from core.models import ACADEMIC_YEAR, VariantDraft  # noqa: E402
from storage.repository import StorageA  # noqa: E402


class TestProjectAV1(unittest.TestCase):
    def setUp(self):
        self.db = StorageA(db_path=":memory:")
        self.catalog = self.db.get_catalog_dict()

    def tearDown(self):
        self.db.close()

    def test_f12_short_date_parsing_uses_academic_year(self):
        start_dt = parse_short_dt("01.05 23:00")
        deadline_dt = parse_short_dt("02.05 00:15")
        self.assertEqual(start_dt, datetime(ACADEMIC_YEAR, 5, 1, 23, 0))
        self.assertEqual(deadline_dt, datetime(ACADEMIC_YEAR, 5, 2, 0, 15))

    def test_f10_f11_midnight_crossing_calculation(self):
        start_dt = parse_short_dt("01.05 23:00")
        blocks, end_dt, midnights = compute_program_timeline(start_dt, ["F1", "F2"], self.catalog, gap_min=15)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(end_dt, datetime(ACADEMIC_YEAR, 5, 2, 0, 20))
        self.assertEqual(midnights, 1)

    def test_f12_api_payload_contains_full_dates_and_object_array(self):
        v = VariantDraft(
            name="Вариант А",
            hall_code="Зал 1",
            start_dt=parse_short_dt("01.05 23:00"),
            deadline_dt=parse_short_dt("02.05 00:15"),
            film_codes=["F1", "F2"],
        )
        payload, idem_key, _, _ = build_api_payload("CASE-2026-001", "CUR-01", v, self.catalog)
        self.assertEqual(payload["sender_code"], "CUR-01")
        self.assertEqual(payload["start_datetime"], f"{ACADEMIC_YEAR}-05-01T23:00")
        self.assertEqual(payload["deadline_datetime"], f"{ACADEMIC_YEAR}-05-02T00:15")
        self.assertIsInstance(payload["items"], list)
        self.assertEqual(len(payload["items"]), 2)
        self.assertTrue(idem_key.startswith("CASE-2026-001-"))

    def test_f13_double_click_idempotency_sends_single_command(self):
        v = VariantDraft(
            name="Вариант А",
            hall_code="Зал 1",
            start_dt=parse_short_dt("01.05 22:30"),
            deadline_dt=parse_short_dt("02.05 00:15"),
            film_codes=["F1", "F2"],
        )
        created1, key1 = self.db.send_variant_idempotent("CASE-2026-001", "CUR-01", v, self.catalog)
        created2, key2 = self.db.send_variant_idempotent("CASE-2026-001", "CUR-01", v, self.catalog)

        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(key1, key2)
        self.assertEqual(len(self.db.get_sent_commands("CASE-2026-001")), 1)

    def test_a3_find_next_published_b_sql_lookup(self):
        res = self.db.find_next_published_b("Зал 1", parse_short_dt("01.05 23:00"))
        self.assertIn("PUB-B-01", res)


if __name__ == "__main__":
    unittest.main(verbosity=2)
