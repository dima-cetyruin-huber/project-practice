import json
import tkinter as tk
from datetime import datetime
from tkinter import ttk, messagebox
from typing import List, Optional

from core import SessionSlot, ScheduleCalculator, OverlapError
from core.calculator import DATE_FMT
from storage import Database
from .widgets import create_treeview

class CinemaApp(tk.Tk):
    def __init__(self, db: Optional[Database] = None):
        super().__init__()
        self.title("Проект B — Планировщик кинотеатра (V1)")
        self.geometry("1120x720")
        self.db = db or Database()

        self.selected_program_id: Optional[int] = None
        self.editing_program_id: Optional[int] = None
        self.editing_request_no: Optional[str] = None
        self.editor_slots: List[SessionSlot] = []

        halls = self.db.get_halls()
        self.halls_map = {h["name"]: h["id"] for h in halls}
        self.halls_rev = {h["id"]: h["name"] for h in halls}

        self.movies_by_id = {m["id"]: m for m in self.db.get_movies()}
        self.movies_map = {f"{m['title']} ({m['duration_min']} мин.)": m for m in self.movies_by_id.values()}

        self._build_ui()
        self.refresh_b1()

    def _build_ui(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        self.tabs = {
            "b1": ttk.Frame(self.notebook),
            "b2": ttk.Frame(self.notebook),
            "b3": ttk.Frame(self.notebook),
        }
        self.notebook.add(self.tabs["b1"], text="B1. Суточная афиша")
        self.notebook.add(self.tabs["b2"], text="B2. Разбор заявки и карточка")
        self.notebook.add(self.tabs["b3"], text="B3. Проверка и проведение")

        self._build_b1()
        self._build_b2()
        self._build_b3()

    # --- B1: Суточная афиша ---
    def _build_b1(self):
        tab = self.tabs["b1"]
        ff = ttk.LabelFrame(tab, text="Отбор программ", padding=8)
        ff.pack(fill=tk.X, padx=8, pady=6)

        ttk.Label(ff, text="Зал:").grid(row=0, column=0, padx=4)
        self.b1_hall_var = tk.StringVar(value="Все")
        ttk.Combobox(ff, textvariable=self.b1_hall_var, values=["Все", *self.halls_map], state="readonly", width=18).grid(row=0, column=1, padx=4)

        ttk.Label(ff, text="Дата (ГГГГ-ММ-ДД):").grid(row=0, column=2, padx=4)
        self.b1_date_var = tk.StringVar()
        ttk.Entry(ff, textvariable=self.b1_date_var, width=14).grid(row=0, column=3, padx=4)

        ttk.Label(ff, text="Фильм:").grid(row=0, column=4, padx=4)
        self.b1_movie_var = tk.StringVar(value="Все")
        ttk.Combobox(ff, textvariable=self.b1_movie_var, values=["Все", *self.movies_map], state="readonly", width=28).grid(row=0, column=5, padx=4)

        ttk.Button(ff, text="Найти", command=self.refresh_b1).grid(row=0, column=6, padx=6)
        ttk.Button(ff, text="Сброс", command=self.reset_b1).grid(row=0, column=7, padx=4)

        bar = ttk.Frame(tab)
        bar.pack(fill=tk.X, padx=8, pady=4)
        self.b1_count_lbl = ttk.Label(bar, text="Найдено совпадений: 0", font=("Segoe UI", 10, "bold"))
        self.b1_count_lbl.pack(side=tk.LEFT)

        ttk.Button(bar, text="+ Новая программа (B3)", command=self.open_new_in_b3).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="Открыть разбор (B2)", command=self.open_selected_in_b2).pack(side=tk.RIGHT, padx=4)

        self.b1_tree = create_treeview(tab, [
            ("code", "Ключ программы", 140),
            ("date", "Дата афиши", 130),
            ("hall", "Зал", 170),
            ("start", "Начало", 100),
            ("status", "Статус", 130),
            ("basis", "Заявка A", 150),
        ], height=18)
        self.b1_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
        self.b1_tree.bind("<<TreeviewSelect>>", lambda _: self._sync_b1_selection())
        self.b1_tree.bind("<Double-1>", lambda _: self.open_selected_in_b2())

        self.b1_empty_lbl = ttk.Label(tab, text="", foreground="firebrick")
        self.b1_empty_lbl.pack(pady=4)

    def _sync_b1_selection(self):
        sel = self.b1_tree.selection()
        if sel:
            self.selected_program_id = int(sel[0])

    def reset_b1(self):
        self.b1_hall_var.set("Все")
        self.b1_date_var.set("")
        self.b1_movie_var.set("Все")
        self.refresh_b1()

    def refresh_b1(self):
        hall_id = self.halls_map.get(self.b1_hall_var.get())
        movie_row = self.movies_map.get(self.b1_movie_var.get())
        rows = self.db.get_programs(hall_id, self.b1_date_var.get(), movie_row["id"] if movie_row else None)

        self.b1_tree.delete(*self.b1_tree.get_children())
        for r in rows:
            self.b1_tree.insert("", tk.END, iid=str(r["id"]), values=(
                r["code"], r["program_date"], r["hall_name"], r["start_time"],
                r["status"], r["source_request_no"] or "—",
            ))

        self.b1_count_lbl.config(text=f"Найдено совпадений: {len(rows)}")
        self.b1_empty_lbl.config(
            text="" if rows else "По заданным условиям программ не найдено. Измените отбор или нажмите «Сброс»."
        )

        if self.selected_program_id and self.b1_tree.exists(str(self.selected_program_id)):
            self.b1_tree.selection_set(str(self.selected_program_id))
            self.b1_tree.see(str(self.selected_program_id))

    def open_selected_in_b2(self):
        if not self.selected_program_id:
            messagebox.showinfo("Выбор", "Выберите программу в таблице B1.")
            return
        self.load_b2_program(self.selected_program_id)
        self.notebook.select(self.tabs["b2"])

    # --- B2: Разбор заявки и карточка ---
    def _build_b2(self):
        tab = self.tabs["b2"]
        top = ttk.LabelFrame(tab, text="Вход из модуля A по номеру заявки (демо: REQ-101)", padding=8)
        top.pack(fill=tk.X, padx=8, pady=6)

        ttk.Label(top, text="Номер заявки A:").pack(side=tk.LEFT, padx=4)
        self.b2_req_var = tk.StringVar(value="REQ-101")
        ttk.Entry(top, textvariable=self.b2_req_var, width=16).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Открыть и сравнить", command=self.load_request_a_in_b2).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Вернуть на исправление (A)", command=self.return_request_a_dialog).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Передать в B3 (без ручного копирования)", command=self.transfer_req_to_b3).pack(side=tk.LEFT, padx=4)

        self.b2_compare_text = tk.Text(tab, height=6, bg="#f8f9fa")
        self.b2_compare_text.pack(fill=tk.X, padx=8, pady=4)

        mid = ttk.LabelFrame(tab, text="Сеансы выбранной программы (полная дата окончания, паузы, переход через полночь)", padding=8)
        mid.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

        self.b2_info_lbl = ttk.Label(mid, text="Программа не выбрана", font=("Segoe UI", 10, "bold"))
        self.b2_info_lbl.pack(anchor=tk.W, pady=4)

        self.b2_tree = create_treeview(mid, [
            ("pos", "№", 50),
            ("movie", "Фильм", 220),
            ("dur", "Длит. (мин)", 100),
            ("clean", "Пауза (мин)", 100),
            ("start", "Начало (дата/время)", 160),
            ("end", "Окончание (дата/время)", 160),
            ("midnight", "Через полночь", 110),
        ], height=10)
        self.b2_tree.pack(fill=tk.BOTH, expand=True)

        actions = ttk.Frame(tab)
        actions.pack(fill=tk.X, padx=8, pady=6)
        ttk.Button(actions, text="← Вернуться в B1 (сохранить выделение)", command=self.back_to_b1).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text="Редактировать в B3", command=self.edit_current_in_b3).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text="Отменить программу (освободить слот)", command=self.cancel_current_program).pack(side=tk.LEFT, padx=4)

    def back_to_b1(self):
        self.refresh_b1()
        self.notebook.select(self.tabs["b1"])

    def load_b2_program(self, program_id: int):
        self.selected_program_id = program_id
        prog, items = self.db.get_program_details(program_id)
        if not prog:
            return
        self.b2_info_lbl.config(
            text=f"Ключ: {prog['code']} | Зал: {prog['hall_name']} | Дата: {prog['program_date']} | Статус: {prog['status']}"
        )
        self.b2_tree.delete(*self.b2_tree.get_children())
        base_date = prog["program_date"]
        for it in items:
            self.b2_tree.insert("", tk.END, values=(
                it["position"], it["movie_title"], it["duration_min"],
                it["cleanup_min"], it["start_at"], it["end_at"],
                "ДА (> 00:00)" if it["end_at"][:10] > base_date else "Нет",
            ))

    def load_request_a_in_b2(self):
        req_no = self.b2_req_var.get().strip()
        req = self.db.get_request_a(req_no)
        self.b2_compare_text.delete("1.0", tk.END)
        if not req:
            self.b2_compare_text.insert(tk.END, f"Заявка {req_no} не найдена в модуле A.")
            return

        req_titles = [self.movies_by_id[mid]["title"] for mid in json.loads(req["movie_ids_json"]) if mid in self.movies_by_id]
        lines = [
            f"ЗАЯВКА ИЗ МОДУЛЯ A: {req['request_no']} (Статус: {req['status']})",
            f"Зал: {self.halls_rev.get(req['hall_id'])} | Дата: {req['program_date']} | Старт: {req['start_time']} | Пауза: {req['cleanup_min']} мин.",
            f"Фильмы: {', '.join(req_titles)}",
        ]
        if req["return_reason"]:
            lines.append(f"Причина возврата: {req['return_reason']}")

        if self.selected_program_id:
            prog, items = self.db.get_program_details(self.selected_program_id)
            cur_titles = [i["movie_title"] for i in items]
            match = req["hall_id"] == prog["hall_id"] and req["program_date"] == prog["program_date"] and req_titles == cur_titles
            lines.append(f"Сверка с {prog['code']}: {'СОВПАДАЕТ' if match else 'ЕСТЬ РАСХОЖДЕНИЯ'}")

        self.b2_compare_text.insert(tk.END, "\n".join(lines))

    def return_request_a_dialog(self):
        req_no = self.b2_req_var.get().strip()
        if not self.db.get_request_a(req_no):
            messagebox.showerror("Ошибка", "Сначала откройте существующую заявку A.")
            return
        win = tk.Toplevel(self)
        win.title(f"Возврат заявки {req_no}")
        ttk.Label(win, text="Укажите обязательную причину возврата:").pack(padx=10, pady=6)
        reason_var = tk.StringVar()
        ttk.Entry(win, textvariable=reason_var, width=45).pack(padx=10, pady=4)

        def submit():
            reason = reason_var.get().strip()
            if not reason:
                messagebox.showwarning("Внимание", "Причина возврата обязательна.", parent=win)
                return
            self.db.return_request_a(req_no, reason)
            win.destroy()
            self.load_request_a_in_b2()

        ttk.Button(win, text="Подтвердить возврат", command=submit).pack(pady=8)

    def transfer_req_to_b3(self):
        req_no = self.b2_req_var.get().strip()
        req = self.db.get_request_a(req_no)
        if not req:
            messagebox.showerror("Ошибка", "Заявка не найдена.")
            return

        self.editing_program_id = None
        self.editing_request_no = req_no
        self.b3_hall_var.set(self.halls_rev[req["hall_id"]])
        self.b3_date_var.set(req["program_date"])
        self.b3_start_var.set(req["start_time"])
        self.editor_slots = [
            SessionSlot(idx, mid, self.movies_by_id[mid]["title"], self.movies_by_id[mid]["duration_min"], req["cleanup_min"])
            for idx, mid in enumerate(json.loads(req["movie_ids_json"]), start=1)
            if mid in self.movies_by_id
        ]
        self._refresh_b3_list()
        self.notebook.select(self.tabs["b3"])

    def edit_current_in_b3(self):
        if not self.selected_program_id:
            return
        prog, items = self.db.get_program_details(self.selected_program_id)
        self.editing_program_id = prog["id"]
        self.editing_request_no = prog["source_request_no"]
        self.b3_hall_var.set(prog["hall_name"])
        self.b3_date_var.set(prog["program_date"])
        self.b3_start_var.set(prog["start_time"])
        self.editor_slots = [
            SessionSlot(i["position"], i["movie_id"], i["movie_title"], i["duration_min"], i["cleanup_min"])
            for i in items
        ]
        self._refresh_b3_list()
        self.notebook.select(self.tabs["b3"])

    def cancel_current_program(self):
        if not self.selected_program_id:
            return
        prog, _ = self.db.get_program_details(self.selected_program_id)
        if prog["status"] == "CANCELLED":
            messagebox.showinfo("Инфо", "Программа уже отменена.")
            return
        if not messagebox.askyesno("Подтверждение", f"Отменить программу {prog['code']} и освободить занятый период?"):
            return
        self.db.cancel_program(prog["id"])
        self.load_b2_program(prog["id"])
        self.refresh_b1()
        messagebox.showinfo("Отменено", f"Программа {prog['code']} отменена. Временной интервал освобождён.")

    # --- B3: Проверка и проведение ---
    def _build_b3(self):
        tab = self.tabs["b3"]
        form = ttk.LabelFrame(tab, text="Параметры суточной программы (* — обязательные поля)", padding=8)
        form.pack(fill=tk.X, padx=8, pady=6)

        ttk.Label(form, text="Зал *:").grid(row=0, column=0, padx=4, sticky=tk.W)
        self.b3_hall_var = tk.StringVar(value=next(iter(self.halls_map)))
        ttk.Combobox(form, textvariable=self.b3_hall_var, values=list(self.halls_map), state="readonly", width=18).grid(row=0, column=1, padx=4)

        ttk.Label(form, text="Дата афиши * (ГГГГ-ММ-ДД):").grid(row=0, column=2, padx=4)
        self.b3_date_var = tk.StringVar(value="2026-12-15")
        self.b3_date_entry = tk.Entry(form, textvariable=self.b3_date_var, width=14)
        self.b3_date_entry.grid(row=0, column=3, padx=4)

        ttk.Label(form, text="Время старта * (ЧЧ:ММ):").grid(row=0, column=4, padx=4)
        self.b3_start_var = tk.StringVar(value="22:00")
        self.b3_start_entry = tk.Entry(form, textvariable=self.b3_start_var, width=10)
        self.b3_start_entry.grid(row=0, column=5, padx=4)

        add_bar = ttk.LabelFrame(tab, text="Состав и порядок фильмов в программе", padding=8)
        add_bar.pack(fill=tk.X, padx=8, pady=4)

        ttk.Label(add_bar, text="Фильм *:").pack(side=tk.LEFT, padx=4)
        self.b3_movie_var = tk.StringVar(value=next(iter(self.movies_map)))
        ttk.Combobox(add_bar, textvariable=self.b3_movie_var, values=list(self.movies_map), state="readonly", width=30).pack(side=tk.LEFT, padx=4)

        ttk.Label(add_bar, text="Пауза/уборка * (мин.):").pack(side=tk.LEFT, padx=4)
        self.b3_clean_var = tk.StringVar(value="20")
        self.b3_clean_entry = tk.Entry(add_bar, textvariable=self.b3_clean_var, width=6)
        self.b3_clean_entry.pack(side=tk.LEFT, padx=4)

        ttk.Button(add_bar, text="+ Добавить фильм", command=self.b3_add_movie).pack(side=tk.LEFT, padx=4)
        ttk.Button(add_bar, text="↑ Выше", command=lambda: self.b3_move(-1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(add_bar, text="↓ Ниже", command=lambda: self.b3_move(1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(add_bar, text="Удалить", command=self.b3_remove_movie).pack(side=tk.LEFT, padx=4)

        self.b3_tree = create_treeview(tab, [
            ("pos", "Порядок", 90),
            ("title", "Фильм", 280),
            ("dur", "Длительность (мин.)", 160),
            ("clean", "Пауза (мин.)", 140),
        ], height=7)
        self.b3_tree.pack(fill=tk.X, padx=8, pady=4)

        prev_frame = ttk.LabelFrame(tab, text="Предварительный расчёт расписания (без записи в БД — Ф-03 / Ф-04)", padding=6)
        prev_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        self.b3_preview_text = tk.Text(prev_frame, height=8, bg="#eef6ff")
        self.b3_preview_text.pack(fill=tk.BOTH, expand=True)

        btns = ttk.Frame(tab)
        btns.pack(fill=tk.X, padx=8, pady=6)
        ttk.Button(btns, text="Рассчитать расписание (предпросмотр)", command=self.b3_preview_calc).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Сохранить черновик", command=lambda: self.b3_commit(publish=False)).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Опубликовать сеансы", command=lambda: self.b3_commit(publish=True)).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Отмена (не менять БД)", command=self.b3_cancel_edit).pack(side=tk.RIGHT, padx=4)

    def open_new_in_b3(self):
        self.editing_program_id = None
        self.editing_request_no = None
        self.editor_slots = []
        self._refresh_b3_list()
        self.notebook.select(self.tabs["b3"])

    def _refresh_b3_list(self):
        self.b3_tree.delete(*self.b3_tree.get_children())
        for idx, s in enumerate(self.editor_slots, start=1):
            s.position = idx
            self.b3_tree.insert("", tk.END, iid=str(idx - 1), values=(idx, s.movie_title, s.duration_min, s.cleanup_min))

    def b3_add_movie(self):
        self.b3_clean_entry.config(bg="white")
        try:
            clean_min = int(self.b3_clean_var.get())
            if clean_min < 0:
                raise ValueError
        except ValueError:
            self.b3_clean_entry.config(bg="#ffcccc")
            messagebox.showerror("Ошибка ввода", "Пауза должна быть неотрицательным целым числом (в минутах).")
            return

        m = self.movies_map[self.b3_movie_var.get()]
        self.editor_slots.append(SessionSlot(len(self.editor_slots) + 1, m["id"], m["title"], m["duration_min"], clean_min))
        self._refresh_b3_list()

    def b3_move(self, delta: int):
        sel = self.b3_tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        new_idx = idx + delta
        if 0 <= new_idx < len(self.editor_slots):
            self.editor_slots[idx], self.editor_slots[new_idx] = self.editor_slots[new_idx], self.editor_slots[idx]
            self._refresh_b3_list()
            self.b3_tree.selection_set(str(new_idx))

    def b3_remove_movie(self):
        sel = self.b3_tree.selection()
        if sel:
            del self.editor_slots[int(sel[0])]
            self._refresh_b3_list()

    def _validate_b3_fields(self) -> bool:
        self.b3_date_entry.config(bg="white")
        self.b3_start_entry.config(bg="white")
        valid = True

        try:
            datetime.strptime(self.b3_date_var.get().strip(), DATE_FMT)
        except ValueError:
            self.b3_date_entry.config(bg="#ffcccc")
            valid = False

        try:
            hh, mm = map(int, self.b3_start_var.get().strip().split(":"))
            if not (0 <= hh <= 23 and 0 <= mm <= 59):
                raise ValueError
        except ValueError:
            self.b3_start_entry.config(bg="#ffcccc")
            valid = False

        if not valid:
            messagebox.showerror("Ошибка валидации", "Проверьте подсвеченные красным поля. Введённый ввод сохранён.")
            return False
        if not self.editor_slots:
            messagebox.showerror("Ошибка валидации", "Добавьте хотя бы один фильм в программу.")
            return False
        return True

    def b3_preview_calc(self):
        if not self._validate_b3_fields():
            return
        calc_items, summary = ScheduleCalculator.calculate(
            self.b3_date_var.get().strip(), self.b3_start_var.get().strip(), self.editor_slots
        )
        self.b3_preview_text.delete("1.0", tk.END)
        lines = [
            f"ТАБЛО: Дата {summary['program_date']} | Старт: {summary['first_start']} | Финиш: {summary['last_end']}",
            f"Окончание (ЧЧ:ММ): {summary['end_time_hhmm']} | Суток прошло: {summary['days_passed']} | Сеансов: {summary['total_sessions']}",
            "-" * 75,
            *(f"{it.position}. {it.movie_title}: {it.start_at} -> {it.end_at} ({it.duration_min} мин + пауза {it.cleanup_min} мин)" for it in calc_items),
        ]
        self.b3_preview_text.insert(tk.END, "\n".join(lines))

    def b3_commit(self, publish: bool):
        if not self._validate_b3_fields():
            return
        hall_id = self.halls_map[self.b3_hall_var.get()]
        try:
            new_id = self.db.save_program(
                program_id=self.editing_program_id,
                hall_id=hall_id,
                program_date=self.b3_date_var.get().strip(),
                start_time=self.b3_start_var.get().strip(),
                items=self.editor_slots,
                publish=publish,
                source_request_no=self.editing_request_no,
            )
            self.selected_program_id = new_id
            self.refresh_b1()
            self.load_b2_program(new_id)
            messagebox.showinfo("Успешно", "Сеансы опубликованы!" if publish else "Черновик сохранён.")
            self.notebook.select(self.tabs["b2"])
        except OverlapError as e:
            messagebox.showerror("Запрет публикации: пересечение сеансов (Ф-01)", str(e))

    def b3_cancel_edit(self):
        self.b3_preview_text.delete("1.0", tk.END)
        self.refresh_b1()
        self.notebook.select(self.tabs["b1"])
