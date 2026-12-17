import json
import os
import sys
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.models import ACTOR_CODE
from storage.repository import HallStorage


class TestProjectCV1(unittest.TestCase):
    def setUp(self):
        self.storage = HallStorage(db_path=":memory:", seed_demo=True)
        self.sheet_id = "SHT-2026-0501"

    def tearDown(self):
        self.storage.close()

    def test_receive_sheet_from_b(self):
        """Ф-14: Приём сменной ведомости из B с полными датами ISO."""
        meta = self.storage.get_sheet_meta(self.sheet_id)
        slots = self.storage.get_slots(self.sheet_id)

        self.assertEqual(meta["source_b_key"], "PUB-B-88")
        self.assertEqual(meta["base_version"], 1)
        self.assertEqual(meta["status"], "RECEIVED_FROM_B")
        self.assertEqual(len(slots), 4)

    def test_v1_accept_sheet_and_api_sanitization(self):
        """V1 / Ф-17: Изменение состояния, отправка в B с автором и передача очищенного ответа в A."""
        decision_id = self.storage.accept_sheet_v1(self.sheet_id)
        self.assertEqual(decision_id, 1)

        # Состояние ведомости изменилось после операции дежурного зала
        meta = self.storage.get_sheet_meta(self.sheet_id)
        self.assertEqual(meta["status"], "IN_WORK")

        # В B переданы ключ объекта, версия основания и автор ATT-01
        outbox_b = self.storage.get_outbox_b()
        self.assertEqual(len(outbox_b), 1)
        self.assertEqual(outbox_b[0]["object_key"], self.sheet_id)
        self.assertEqual(outbox_b[0]["base_version"], 1)
        self.assertEqual(outbox_b[0]["author_code"], ACTOR_CODE)
        self.assertEqual(outbox_b[0]["b_confirmed"], 1)

        # В A передана пользовательская часть без внутренних заметок и кодов профилей
        inbox_a = self.storage.get_inbox_a()
        self.assertEqual(len(inbox_a), 1)
        raw_json = inbox_a[0]["public_payload_json"]

        self.assertNotIn("internal_note", raw_json)
        self.assertNotIn("Проверить уровень звука", raw_json)
        self.assertNotIn(ACTOR_CODE, raw_json)

        parsed = json.loads(raw_json)
        self.assertEqual(parsed["sheet_id"], self.sheet_id)
        self.assertEqual(parsed["status"], "IN_WORK")
        self.assertEqual(len(parsed["confirmed_schedule"]), 4)

if __name__ == "__main__":
    unittest.main()