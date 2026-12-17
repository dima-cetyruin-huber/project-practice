import tkinter as tk
from tkinter import messagebox, ttk
from typing import Optional

from core.models import ISO_FMT
from storage.repository import HallStorage


class HallConsoleApp(tk.Tk):
    def __init__(self, db_path: Optional[str] = None):
        super().__init__()
        self.title("Проект C (V1) — Пульт кинозала (Дежурный зала: ATT-01)")
        self.geometry("1060x660")
        self.storage = HallStorage(db_path) if db_path else HallStorage()
        self.sheet_id = "SHT-2026-0501"

        self._build_header()
        self._build_schedule_table()
        self._build_api_panels()
        self.refresh_all()

    def _build_header(self):
        top = ttk.Frame(self, padding=10)
        top.pack(fill=tk.X)

        self.lbl_sheet = ttk.Label(top, font=("Segoe UI", 10, "bold"))
        self.lbl_sheet.pack(side=tk.LEFT)

        ttk.Button(
            top,
            text="Принять ведомость в работу и отправить решение C (API -> B -> A)",
            command=self.action_accept_sheet,
        ).pack(side=tk.RIGHT)

    def _build_schedule_table(self):
        frame = ttk.LabelFrame(self, text="C1. Сменная ведомость из B (полные даты ISO)", padding=8)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)

        cols = ("id", "hall", "film", "copy", "plan_start", "plan_end", "status")
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", height=7)
        headers = {
            "id": "ID",
            "hall": "Зал",
            "film": "Фильм",
            "copy": "Копия",
            "plan_start": "Начало (ISO)",
            "plan_end": "Окончание (ISO)",
            "status": "Статус",
        }
        for col, title in headers.items():
            self.tree.heading(col, text=title)
            self.tree.column(col, width=130 if col != "film" else 240)
        self.tree.column("id", width=45)
        self.tree.pack(fill=tk.BOTH, expand=True)

    def _build_api_panels(self):
        pane = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

        f_b = ttk.LabelFrame(pane, text="Шлюз B (решение C с ключом, версией и автором)", padding=6)
        f_a = ttk.LabelFrame(pane, text="Ответ для куратора A (очищен от заметок и кодов профилей)", padding=6)
        pane.add(f_b, weight=1)
        pane.add(f_a, weight=1)

        self.txt_outbox_b = tk.Text(f_b, height=12, font=("Consolas", 9))
        self.txt_outbox_b.pack(fill=tk.BOTH, expand=True)

        self.txt_inbox_a = tk.Text(f_a, height=12, font=("Consolas", 9))
        self.txt_inbox_a.pack(fill=tk.BOTH, expand=True)

    def refresh_all(self):
        meta = self.storage.get_sheet_meta(self.sheet_id)
        slots = self.storage.get_slots(self.sheet_id)

        self.lbl_sheet.config(
            text=(
                f"Ведомость: {meta['sheet_id']} | Основание B: {meta['source_b_key']} "
                f"(версия v{meta['base_version']}) | Состояние C: {meta['status']}"
            )
        )

        for item in self.tree.get_children():
            self.tree.delete(item)

        for s in slots:
            self.tree.insert(
                "", tk.END,
                values=(
                    s.slot_id,
                    s.hall_name,
                    f"{s.film_code}: {s.film_title}",
                    s.copy_code,
                    s.plan_start.strftime(ISO_FMT),
                    s.plan_end.strftime(ISO_FMT),
                    s.status,
                ),
            )

        self.txt_outbox_b.delete("1.0", tk.END)
        for row in self.storage.get_outbox_b():
            self.txt_outbox_b.insert(
                tk.END,
                f"Decision #{row['decision_id']} | Ключ: {row['object_key']} | "
                f"Версия B: v{row['base_version']} | Автор: {row['author_code']}\n"
                f"{row['payload_json']}\n{'-'*55}\n",
            )

        self.txt_inbox_a.delete("1.0", tk.END)
        for row in self.storage.get_inbox_a():
            self.txt_inbox_a.insert(
                tk.END,
                f"Сообщение A #{row['msg_id']} | Ключ: {row['object_key']} | {row['delivered_at']}\n"
                f"{row['public_payload_json']}\n{'-'*55}\n",
            )

    def action_accept_sheet(self):
        decision_id = self.storage.accept_sheet_v1(self.sheet_id)
        self.refresh_all()
        messagebox.showinfo(
            "V1 Выполнено",
            f"Решение C #{decision_id} сохранено в B и передано в A.",
        )