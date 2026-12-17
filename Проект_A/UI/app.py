import tkinter as tk
from datetime import datetime, timedelta
from tkinter import messagebox, ttk
from typing import Dict, Iterable, Sequence, Tuple

from core.calculator import compute_program_timeline, parse_short_dt
from core.models import ACADEMIC_YEAR, FilmItem, VariantDraft
from storage.repository import StorageA


def _build_treeview(parent: tk.Misc, columns_spec: Sequence[Tuple[str, str, int]], height: int = 10) -> ttk.Treeview:
    col_ids = [c[0] for c in columns_spec]
    tree = ttk.Treeview(parent, columns=col_ids, show="headings", height=height)
    for cid, heading, width in columns_spec:
        tree.heading(cid, text=heading)
        tree.column(cid, width=width, anchor=tk.W)
    return tree


def _fill_treeview(tree: ttk.Treeview, rows: Iterable[tuple]):
    tree.delete(*tree.get_children())
    for row in rows:
        tree.insert("", tk.END, values=row)


class CuratorCabinetApp(tk.Tk):
    def __init__(self, db_path: str = "cinema_project_a.db"):
        super().__init__()
        self.title("Проект A — Кабинет куратора показа (V1)")
        self.geometry("1160x760")
        self.minsize(1020, 680)

        self.db = StorageA(db_path=db_path)
        self.catalog: Dict[str, FilmItem] = self.db.get_catalog_dict()

        self.variants: Dict[str, VariantDraft] = {
            "A": VariantDraft(
                name="Вариант А (Основной)",
                hall_code="Зал 1",
                start_dt=datetime(ACADEMIC_YEAR, 5, 1, 23, 0),
                deadline_dt=datetime(ACADEMIC_YEAR, 5, 2, 0, 15),
                film_codes=["F1", "F2"],
            ),
            "B": VariantDraft(
                name="Вариант Б (Альтернативный)",
                hall_code="Зал 1",
                start_dt=datetime(ACADEMIC_YEAR, 5, 1, 23, 0),
                deadline_dt=datetime(ACADEMIC_YEAR, 5, 2, 0, 15),
                film_codes=["F2", "F1"],
            ),
        }
        self.active_variant_key = "A"
        self.active_case_id = "CASE-2026-001"
        self._ui_sending_lock = False

        self._build_header()
        self._build_notebook()
        self._refresh_all()

    def _build_header(self):
        top = ttk.Frame(self, padding=(10, 8))
        top.pack(fill=tk.X)

        ttk.Label(top, text="Профиль:", font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT)
        self.curator_var = tk.StringVar(value="CUR-01")
        ttk.Combobox(top, textvariable=self.curator_var, values=["CUR-01"], width=12, state="readonly").pack(
            side=tk.LEFT, padx=(4, 16)
        )

        ttk.Label(top, text=f"Учебный год: {ACADEMIC_YEAR}", font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(0, 16))

        ttk.Label(top, text="Заявка:", font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT)
        self.case_var = tk.StringVar(value=self.active_case_id)
        self.cb_case = ttk.Combobox(top, textvariable=self.case_var, width=18, state="readonly")
        self.cb_case.pack(side=tk.LEFT, padx=4)
        self.cb_case.bind("<<ComboboxSelected>>", lambda _e: self._on_select_case())

        ttk.Button(top, text="+ Новая заявка", command=self._create_new_case).pack(side=tk.LEFT, padx=4)

        self.status_banner = ttk.Label(top, text="", foreground="#1b4f72", font=("Segoe UI", 9, "bold"))
        self.status_banner.pack(side=tk.RIGHT)

    def _build_notebook(self):
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        self.tab_a1 = ttk.Frame(self.nb, padding=10)
        self.tab_a2 = ttk.Frame(self.nb, padding=10)
        self.tab_a3 = ttk.Frame(self.nb, padding=10)
        self.tab_a4 = ttk.Frame(self.nb, padding=10)

        self.nb.add(self.tab_a1, text="A1. Каталог и копии")
        self.nb.add(self.tab_a2, text="A2. Подборка фильмов (Ф-11)")
        self.nb.add(self.tab_a3, text="A3. Сравнение дат")
        self.nb.add(self.tab_a4, text="A4. Заявки на показ (Ф-12)")
        self.nb.bind("<<NotebookTabChanged>>", lambda _e: self._refresh_current_tab())

        self._build_a1_catalog()
        self._build_a2_builder()
        self._build_a3_compare()
        self._build_a4_requests()

    # --- A1. Каталог ---
    def _build_a1_catalog(self):
        flt = ttk.LabelFrame(self.tab_a1, text="Фильтр каталога фильмов", padding=8)
        flt.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(flt, text="Макс. длительность (мин):").pack(side=tk.LEFT)
        self.max_dur_var = tk.StringVar(value="120")
        ttk.Entry(flt, textvariable=self.max_dur_var, width=8).pack(side=tk.LEFT, padx=6)

        self.only_free_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(flt, text="Только свободные копии (FREE)", variable=self.only_free_var).pack(side=tk.LEFT, padx=10)

        ttk.Button(flt, text="Применить отбор", command=self._refresh_a1_table).pack(side=tk.LEFT, padx=4)
        ttk.Button(flt, text="Сбросить", command=self._reset_a1_filter).pack(side=tk.LEFT, padx=4)

        self.tree_a1 = _build_treeview(
            self.tab_a1,
            [
                ("code", "Код", 80),
                ("title", "Название фильма", 340),
                ("duration", "Длительность (мин)", 140),
                ("copy", "Копия", 100),
                ("status", "Статус копии", 120),
                ("busy_until", "Занята до", 160),
            ],
            height=14,
        )
        self.tree_a1.pack(fill=tk.BOTH, expand=True)

        actions = ttk.Frame(self.tab_a1, padding=(0, 8))
        actions.pack(fill=tk.X)
        ttk.Button(actions, text="Добавить в Вариант А", command=lambda: self._add_film_from_a1("A")).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        ttk.Button(actions, text="Добавить в Вариант Б", command=lambda: self._add_film_from_a1("B")).pack(side=tk.LEFT)

    def _reset_a1_filter(self):
        self.max_dur_var.set("120")
        self.only_free_var.set(False)
        self._refresh_a1_table()

    def _refresh_a1_table(self):
        try:
            max_dur = int(self.max_dur_var.get())
        except ValueError:
            max_dur = 999
        only_free = self.only_free_var.get()

        rows = (
            (f.film_code, f.title, f.duration_min, f.copy_code, f.copy_status, f.busy_until or "—")
            for f in self.catalog.values()
            if f.duration_min <= max_dur and (not only_free or f.copy_status == "FREE")
        )
        _fill_treeview(self.tree_a1, rows)

    def _add_film_from_a1(self, target_key: str):
        sel = self.tree_a1.selection()
        if not sel:
            messagebox.showinfo("Выбор фильма", "Выберите фильм в таблице каталога.")
            return
        vals = self.tree_a1.item(sel[0], "values")
        code, status = vals[0], vals[4]
        if status != "FREE" and not messagebox.askyesno(
            "Копия занята",
            f"Копия фильма {code} имеет статус BUSY (до {vals[5]}). Всё равно добавить в черновик?",
        ):
            return
        self.variants[target_key].film_codes.append(code)
        self.active_variant_key = target_key
        self.var_choice.set(target_key)
        self.nb.select(self.tab_a2)
        self._refresh_a2_view()

    # --- A2. Подборка фильмов и лента Ф-11 ---
    def _build_a2_builder(self):
        top_ctrl = ttk.LabelFrame(self.tab_a2, text="Параметры подборки (Ф-10 / Ф-12)", padding=8)
        top_ctrl.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(top_ctrl, text="Редактируемая версия:").grid(row=0, column=0, sticky=tk.W)
        self.var_choice = tk.StringVar(value="A")
        ttk.Radiobutton(
            top_ctrl, text="Вариант А (Основной)", variable=self.var_choice, value="A", command=self._switch_variant
        ).grid(row=0, column=1, padx=6)
        ttk.Radiobutton(
            top_ctrl, text="Вариант Б (Альтернативный)", variable=self.var_choice, value="B", command=self._switch_variant
        ).grid(row=0, column=2, padx=6)

        ttk.Button(top_ctrl, text="Сохранить А как Вариант Б (альтернативная версия)", command=self._clone_a_to_b).grid(
            row=0, column=3, columnspan=3, sticky=tk.W, padx=12
        )

        ttk.Label(top_ctrl, text="Зал:").grid(row=1, column=0, sticky=tk.W, pady=(8, 0))
        self.hall_var = tk.StringVar(value="Зал 1")
        ttk.Combobox(top_ctrl, textvariable=self.hall_var, values=["Зал 1", "Зал 2"], width=12, state="readonly").grid(
            row=1, column=1, sticky=tk.W, pady=(8, 0)
        )

        ttk.Label(top_ctrl, text="Дата старта (ДД.ММ ЧЧ:ММ):").grid(row=1, column=2, sticky=tk.E, pady=(8, 0))
        self.start_str_var = tk.StringVar(value="01.05 23:00")
        ttk.Entry(top_ctrl, textvariable=self.start_str_var, width=16).grid(row=1, column=3, sticky=tk.W, padx=6, pady=(8, 0))

        ttk.Label(top_ctrl, text="Предельное окончание (ДД.ММ ЧЧ:ММ):").grid(row=1, column=4, sticky=tk.E, pady=(8, 0))
        self.deadline_str_var = tk.StringVar(value="02.05 00:15")
        ttk.Entry(top_ctrl, textvariable=self.deadline_str_var, width=16).grid(row=1, column=5, sticky=tk.W, padx=6, pady=(8, 0))

        ttk.Button(top_ctrl, text="Применить и пересчитать", command=self._apply_a2_params).grid(
            row=1, column=6, padx=8, pady=(8, 0)
        )

        left_box = ttk.LabelFrame(self.tab_a2, text="Порядок фильмов в подборке", padding=6)
        left_box.pack(fill=tk.BOTH, expand=True)

        self.tree_a2 = _build_treeview(
            left_box,
            [
                ("ord", "№", 45),
                ("code", "Код", 70),
                ("title", "Фильм", 280),
                ("dur", "Мин", 60),
                ("start", "Старт", 130),
                ("end", "Окончание", 130),
            ],
            height=7,
        )
        self.tree_a2.pack(fill=tk.BOTH, expand=True)

        btn_bar = ttk.Frame(left_box, padding=(0, 6))
        btn_bar.pack(fill=tk.X)
        ttk.Button(btn_bar, text="↑ Выше", command=lambda: self._move_film(-1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_bar, text="↓ Ниже", command=lambda: self._move_film(1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_bar, text="Удалить из подборки", command=self._remove_film_a2).pack(side=tk.LEFT, padx=8)
        ttk.Button(btn_bar, text="Сохранить черновик локально", command=self._save_local_draft).pack(side=tk.RIGHT)

        tl_box = ttk.LabelFrame(
            self.tab_a2,
            text="Ф-11. Общая лента показа с отметкой полуночи (выбор даты не меняет опубликованную афишу B)",
            padding=8,
        )
        tl_box.pack(fill=tk.X, pady=(8, 0))

        sandbox_bar = ttk.Frame(tl_box)
        sandbox_bar.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(sandbox_bar, text="Дата просмотра на ленте:").pack(side=tk.LEFT)
        self.preview_date_var = tk.StringVar(value="01.05")
        ttk.Entry(sandbox_bar, textvariable=self.preview_date_var, width=8).pack(side=tk.LEFT, padx=6)
        ttk.Button(sandbox_bar, text="Показать на дату", command=self._draw_timeline_canvas).pack(side=tk.LEFT)
        self.tl_summary_lbl = ttk.Label(sandbox_bar, text="", font=("Segoe UI", 9, "bold"))
        self.tl_summary_lbl.pack(side=tk.RIGHT)

        self.timeline_canvas = tk.Canvas(tl_box, height=135, bg="#ffffff", highlightthickness=1, highlightbackground="#cccccc")
        self.timeline_canvas.pack(fill=tk.X)
        self.timeline_canvas.bind("<Configure>", lambda _e: self._draw_timeline_canvas())

    def _switch_variant(self):
        self.active_variant_key = self.var_choice.get()
        v = self.variants[self.active_variant_key]
        self.hall_var.set(v.hall_code)
        self.start_str_var.set(v.start_dt.strftime("%d.%m %H:%M"))
        self.deadline_str_var.set(v.deadline_dt.strftime("%d.%m %H:%M"))
        self.preview_date_var.set(v.start_dt.strftime("%d.%m"))
        self._refresh_a2_view()

    def _clone_a_to_b(self):
        va = self.variants["A"]
        self.variants["B"] = VariantDraft(
            name="Вариант Б (Альтернативный)",
            hall_code=va.hall_code,
            start_dt=va.start_dt,
            deadline_dt=va.deadline_dt,
            film_codes=list(va.film_codes),
        )
        self.var_choice.set("B")
        self._switch_variant()

    def _apply_a2_params(self):
        try:
            s_dt = parse_short_dt(self.start_str_var.get())
            d_dt = parse_short_dt(self.deadline_str_var.get())
        except ValueError as err:
            messagebox.showerror("Ошибка формата даты", str(err))
            return
        if d_dt <= s_dt:
            messagebox.showerror("Ошибка времени", "Предельное окончание должно быть позже времени старта.")
            return
        v = self.variants[self.active_variant_key]
        v.hall_code = self.hall_var.get()
        v.start_dt = s_dt
        v.deadline_dt = d_dt
        self.preview_date_var.set(s_dt.strftime("%d.%m"))
        self._refresh_a2_view()

    def _move_film(self, delta: int):
        sel = self.tree_a2.selection()
        if not sel:
            return
        idx = self.tree_a2.index(sel[0])
        codes = self.variants[self.active_variant_key].film_codes
        new_idx = idx + delta
        if 0 <= new_idx < len(codes):
            codes[idx], codes[new_idx] = codes[new_idx], codes[idx]
            self._refresh_a2_view()
            children = self.tree_a2.get_children()
            if children:
                self.tree_a2.selection_set(children[new_idx])

    def _remove_film_a2(self):
        sel = self.tree_a2.selection()
        if not sel:
            return
        idx = self.tree_a2.index(sel[0])
        del self.variants[self.active_variant_key].film_codes[idx]
        self._refresh_a2_view()

    def _refresh_a2_view(self):
        v = self.variants[self.active_variant_key]
        blocks, _, _ = compute_program_timeline(v.start_dt, v.film_codes, self.catalog)
        rows = (
            (
                b["order"],
                b["film_code"],
                b["title"],
                b["duration_min"],
                b["start"].strftime("%d.%m %H:%M"),
                b["end"].strftime("%d.%m %H:%M"),
            )
            for b in blocks
        )
        _fill_treeview(self.tree_a2, rows)
        self._draw_timeline_canvas()

    def _draw_timeline_canvas(self):
        c = self.timeline_canvas
        c.delete("all")
        v = self.variants[self.active_variant_key]

        try:
            day_str = self.preview_date_var.get().strip()
            preview_day = datetime.strptime(f"{day_str}.{ACADEMIC_YEAR}", "%d.%m.%Y").date()
            sim_start = datetime.combine(preview_day, v.start_dt.time())
            sim_deadline = v.deadline_dt + (sim_start - v.start_dt)
        except ValueError:
            sim_start = v.start_dt
            sim_deadline = v.deadline_dt

        blocks, sim_end, midnights = compute_program_timeline(sim_start, v.film_codes, self.catalog)

        w = max(800, c.winfo_width())
        left_pad, right_pad = 50, 50
        usable_w = w - left_pad - right_pad

        axis_start = sim_start - timedelta(minutes=30)
        axis_end = max(sim_end, sim_deadline) + timedelta(minutes=45)
        total_sec = max(3600.0, (axis_end - axis_start).total_seconds())

        def x_pos(dt: datetime) -> float:
            return left_pad + ((dt - axis_start).total_seconds() / total_sec) * usable_w

        c.create_line(left_pad, 85, w - right_pad, 85, fill="#555555", width=2)

        colors = ("#3498db", "#2ecc71", "#9b59b6", "#f39c12")
        for i, b in enumerate(blocks):
            x1, x2 = x_pos(b["start"]), x_pos(b["end"])
            c.create_rectangle(x1, 42, x2, 82, fill=colors[i % len(colors)], outline="#1f2d3d")
            c.create_text(
                (x1 + x2) / 2,
                62,
                text=f"{b['film_code']} ({b['duration_min']}м)\n{b['start'].strftime('%H:%M')}-{b['end'].strftime('%H:%M')}",
                fill="white",
                font=("Segoe UI", 8, "bold"),
            )

        next_midnight = datetime.combine(axis_start.date() + timedelta(days=1), datetime.min.time())
        if axis_start <= next_midnight <= axis_end:
            xm = x_pos(next_midnight)
            c.create_line(xm, 15, xm, 115, fill="#e74c3c", width=2, dash=(4, 3))
            c.create_text(xm, 12, text="00:00 ПОЛНОЧЬ", fill="#c0392b", font=("Segoe UI", 8, "bold"))

        xd = x_pos(sim_deadline)
        c.create_line(xd, 25, xd, 115, fill="#d35400", width=2)
        c.create_text(
            xd,
            122,
            text=f"Предел: {sim_deadline.strftime('%d.%m %H:%M')}",
            fill="#d35400",
            font=("Segoe UI", 8, "bold"),
        )

        status_ok = sim_end <= sim_deadline
        verdict = "В ПРЕДЕЛАХ ЛИМИТА" if status_ok else "ПРЕВЫШЕНИЕ ПРЕДЕЛА!"
        self.tl_summary_lbl.config(
            text=f"Окончание: {sim_end.strftime('%d.%m %H:%M')} | Полуночей: {midnights} | {verdict}",
            foreground="#1e8449" if status_ok else "#c0392b",
        )

    # --- A3. Сравнение дат ---
    def _build_a3_compare(self):
        ttk.Label(
            self.tab_a3,
            text="Сопоставление окончания обеих подборок с предельным временем и ближайшим показом в B:",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor=tk.W, pady=(0, 8))

        self.tree_a3 = _build_treeview(
            self.tab_a3,
            [
                ("attr", "Параметр сравнения", 280),
                ("var_a", "Вариант А (Основной)", 360),
                ("var_b", "Вариант Б (Альтернативный)", 360),
            ],
            height=11,
        )
        self.tree_a3.pack(fill=tk.BOTH, expand=True)

        choose_bar = ttk.Frame(self.tab_a3, padding=(0, 10))
        choose_bar.pack(fill=tk.X)
        ttk.Label(choose_bar, text="Выберите вариант для передачи в B (отправляется только выбранный):").pack(side=tk.LEFT)
        self.selected_for_b_var = tk.StringVar(value="A")
        ttk.Radiobutton(choose_bar, text="Вариант А", variable=self.selected_for_b_var, value="A").pack(side=tk.LEFT, padx=8)
        ttk.Radiobutton(choose_bar, text="Вариант Б", variable=self.selected_for_b_var, value="B").pack(side=tk.LEFT, padx=8)

        ttk.Button(choose_bar, text="Перейти к отправке в A4 →", command=lambda: self.nb.select(self.tab_a4)).pack(
            side=tk.RIGHT
        )

    def _refresh_a3_compare(self):
        stats = {}
        for key in ("A", "B"):
            v = self.variants[key]
            _, end_dt, midnights = compute_program_timeline(v.start_dt, v.film_codes, self.catalog)
            next_b = self.db.find_next_published_b(v.hall_code, v.start_dt)
            fits = (
                "ДА (укладывается)"
                if end_dt <= v.deadline_dt
                else f"НЕТ (+{int((end_dt - v.deadline_dt).total_seconds() // 60)} мин)"
            )
            stats[key] = {
                "hall": v.hall_code,
                "order": " -> ".join(v.film_codes) or "Пусто",
                "start": v.start_dt.strftime("%Y-%m-%d %H:%M"),
                "end": end_dt.strftime("%Y-%m-%d %H:%M"),
                "deadline": v.deadline_dt.strftime("%Y-%m-%d %H:%M"),
                "midnights": str(midnights),
                "fits": fits,
                "next_b": next_b,
            }

        rows = [
            ("Зал", stats["A"]["hall"], stats["B"]["hall"]),
            ("Порядок фильмов", stats["A"]["order"], stats["B"]["order"]),
            ("Полная дата старта", stats["A"]["start"], stats["B"]["start"]),
            ("Расчётное окончание", stats["A"]["end"], stats["B"]["end"]),
            ("Предельная дата и время", stats["A"]["deadline"], stats["B"]["deadline"]),
            ("Переходов через полночь", stats["A"]["midnights"], stats["B"]["midnights"]),
            ("Соответствие пределу", stats["A"]["fits"], stats["B"]["fits"]),
            ("Следующий показ в афише B", stats["A"]["next_b"], stats["B"]["next_b"]),
        ]
        _fill_treeview(self.tree_a3, rows)

    # --- A4. Заявки на показ (V1) ---
    def _build_a4_requests(self):
        resp_box = ttk.LabelFrame(self.tab_a4, text="Ответ из B (V1: получение ответа и реакция на предложение времени)", padding=8)
        resp_box.pack(fill=tk.X, pady=(0, 8))

        self.b_response_lbl = ttk.Label(resp_box, text="", foreground="#1b4f72", font=("Segoe UI", 9, "bold"), wraplength=1000)
        self.b_response_lbl.pack(anchor=tk.W)

        react_bar = ttk.Frame(resp_box, padding=(0, 6))
        react_bar.pack(fill=tk.X)
        ttk.Button(
            react_bar,
            text="Получить / обновить ответ из B (предложение 22:30)",
            command=self._simulate_b_proposal,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            react_bar,
            text="Принять предложенное B время (22:30)",
            command=self._accept_b_proposed_time,
        ).pack(side=tk.LEFT)

        send_bar = ttk.Frame(self.tab_a4, padding=(0, 6))
        send_bar.pack(fill=tk.X)

        self.btn_send_b = ttk.Button(
            send_bar,
            text="Отправить выбранный вариант в зал (B)",
            command=self._send_to_b_idempotent,
        )
        self.btn_send_b.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            send_bar,
            text="Тест двойного клика (2 быстрых нажатия)",
            command=self._test_double_click,
        ).pack(side=tk.RIGHT)

        hist_box = ttk.LabelFrame(self.tab_a4, text="Переданные команды в B (полные ISO-даты и массив объектов)", padding=8)
        hist_box.pack(fill=tk.BOTH, expand=True, pady=(8, 0))

        self.tree_hist = _build_treeview(
            hist_box,
            [
                ("id", "№", 45),
                ("hall", "Зал", 80),
                ("start", "Старт (ISO)", 140),
                ("deadline", "Предел (ISO)", 140),
                ("end", "Окончание", 140),
                ("key", "Ключ идемпотентности", 190),
                ("payload", "Массив объектов (JSON)", 360),
            ],
            height=9,
        )
        self.tree_hist.pack(fill=tk.BOTH, expand=True)

    def _send_to_b_idempotent(self):
        if self._ui_sending_lock:
            return
        self._ui_sending_lock = True
        self.btn_send_b.config(state=tk.DISABLED)

        try:
            v = self.variants[self.selected_for_b_var.get()]
            created, idem_key = self.db.send_variant_idempotent(
                case_id=self.active_case_id,
                sender_code=self.curator_var.get(),
                variant=v,
                catalog=self.catalog,
            )
            self._refresh_a4_view()
            if created:
                messagebox.showinfo(
                    "Отправлено в B",
                    f"Заявка {self.active_case_id} передана в B.\nКлюч идемпотентности: {idem_key}",
                )
            else:
                self.status_banner.config(text="Повторная команда подавлена (защита от двойного клика)")
        except ValueError as exc:
            messagebox.showwarning("Ошибка отправки", str(exc))
        finally:
            self.after(500, self._unlock_send_button)

    def _unlock_send_button(self):
        self._ui_sending_lock = False
        self.btn_send_b.config(state=tk.NORMAL)

    def _test_double_click(self):
        self._send_to_b_idempotent()
        self._send_to_b_idempotent()

    def _save_local_draft(self):
        self.db.save_draft(self.active_case_id)
        self._refresh_a4_view()
        messagebox.showinfo("Черновик", f"Черновик заявки {self.active_case_id} сохранён локально.")

    def _simulate_b_proposal(self):
        self.db.record_b_response(
            self.active_case_id,
            "B (ADM-02): Предложено новое время старта 2026-05-01T22:30 для соблюдения предела 00:15.",
        )
        self._refresh_a4_view()

    def _accept_b_proposed_time(self):
        new_start = datetime(ACADEMIC_YEAR, 5, 1, 22, 30)
        v = self.variants[self.selected_for_b_var.get()]
        shift = new_start - v.start_dt
        v.start_dt = new_start
        v.deadline_dt = v.deadline_dt + shift
        self._switch_variant()
        self._refresh_all()
        messagebox.showinfo("Время принято", "Новое время старта 01.05 22:30 применено к выбранному варианту.")

    def _refresh_a4_view(self):
        self.cb_case["values"] = self.db.list_cases()
        c_row = self.db.get_case(self.active_case_id)
        if not c_row:
            return

        self.status_banner.config(text=f"Статус заявки {c_row['case_id']}: {c_row['status']}")
        self.b_response_lbl.config(text=c_row["b_response"] or "Ответ от B ещё не получен.")

        cmds = self.db.get_sent_commands(self.active_case_id)
        _fill_treeview(
            self.tree_hist,
            (
                (
                    cmd["id"],
                    cmd["hall_code"],
                    cmd["start_iso"],
                    cmd["deadline_iso"],
                    cmd["end_iso"],
                    cmd["idempotency_key"],
                    cmd["items_json"],
                )
                for cmd in cmds
            ),
        )

    def _on_select_case(self):
        self.active_case_id = self.case_var.get()
        self._refresh_a4_view()

    def _create_new_case(self):
        new_id = self.db.create_new_case(self.curator_var.get())
        self.active_case_id = new_id
        self.case_var.set(new_id)
        self._refresh_a4_view()

    def _refresh_current_tab(self):
        idx = self.nb.index(self.nb.select())
        refreshers = (self._refresh_a1_table, self._refresh_a2_view, self._refresh_a3_compare, self._refresh_a4_view)
        if 0 <= idx < len(refreshers):
            refreshers[idx]()

    def _refresh_all(self):
        self._refresh_a1_table()
        self._refresh_a2_view()
        self._refresh_a3_compare()
        self._refresh_a4_view()
