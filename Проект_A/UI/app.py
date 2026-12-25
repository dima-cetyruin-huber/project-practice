import tkinter as tk
from tkinter import ttk, messagebox
from common.http_client import ApiError
from Проект_A.storage.repository import CuratorRepository


class CuratorMainWindow(tk.Tk):
    """Главное окно Проекта A (V2) — работа через REST API сервера."""

    def __init__(self, base_url: str = "http://127.0.0.1:8080"):
        super().__init__()
        self.title("Проект A — Кабинет куратора показа (V2 | Профиль: CUR-01)")
        self.geometry("1120x720")
        self.minsize(1024, 680)

        self.repo = CuratorRepository(base_url=base_url)
        self.catalog_items: list[dict] = []
        self.variant_a: list[dict] = []
        self.pending_command_id: str | None = None

        self._build_ui()
        self.refresh_all()

    def _build_ui(self) -> None:
        top_bar = ttk.Frame(self, padding=8)
        top_bar.pack(fill=tk.X)
        ttk.Label(
            top_bar,
            text="Кабинет куратора показа — Профиль: CUR-01 (Клиент-сервер V2)",
            font=("Segoe UI", 11, "bold"),
        ).pack(side=tk.LEFT)
        ttk.Button(top_bar, text="Обновить с сервера (F5)", command=self.refresh_all).pack(side=tk.RIGHT)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        # Вкладка A1: Каталог
        self.tab_a1 = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.tab_a1, text="A1: Каталог фильмов")
        self._build_tab_catalog()

        # Вкладка A2: Подборка и отправка
        self.tab_a2 = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.tab_a2, text="A2: Подборка и отправка (Ф-12)")
        self._build_tab_builder()

        # Вкладка A4: Заявки и обезличенный ответ C
        self.tab_a4 = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.tab_a4, text="A4: Заявки на показ и итоги")
        self._build_tab_cases()

        # Строка состояния
        self.status_var = tk.StringVar(value="Инициализация...")
        status_bar = ttk.Label(self, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=4)
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        self.bind("<F5>", lambda _e: self.refresh_all())
        self.bind("<Control-Return>", lambda _e: self.on_submit_click())

    def _build_tab_catalog(self) -> None:
        cols = ("filmCode", "filmTitle", "durationMin", "hallName")
        self.tree_catalog = ttk.Treeview(self.tab_a1, columns=cols, show="headings", height=16)
        self.tree_catalog.heading("filmCode", text="Код")
        self.tree_catalog.heading("filmTitle", text="Название фильма")
        self.tree_catalog.heading("durationMin", text="Длительность (мин)")
        self.tree_catalog.heading("hallName", text="Рекомендованный зал")
        self.tree_catalog.pack(fill=tk.BOTH, expand=True)

        btn_row = ttk.Frame(self.tab_a1, padding=(0, 8, 0, 0))
        btn_row.pack(fill=tk.X)
        ttk.Button(btn_row, text="Добавить выбранный фильм в подборку →", command=self.on_add_to_variant).pack(
            side=tk.LEFT
        )

    def _build_tab_builder(self) -> None:
        form = ttk.LabelFrame(self.tab_a2, text="Параметры заявки (сохраняются при ошибке сети)", padding=8)
        form.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(form, text="Название программы:").grid(row=0, column=0, sticky=tk.W, padx=4, pady=4)
        self.entry_title = ttk.Entry(form, width=40)
        self.entry_title.insert(0, "Ночной спецпоказ (подборка куратора)")
        self.entry_title.grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(form, text="Дата и время старта (ISO-8601):").grid(row=0, column=2, sticky=tk.W, padx=4, pady=4)
        self.entry_date = ttk.Entry(form, width=28)
        self.entry_date.insert(0, "2026-12-25T23:00:00+07:00")
        self.entry_date.grid(row=0, column=3, padx=4, pady=4)

        ttk.Label(form, text="Зал (ID):").grid(row=0, column=4, sticky=tk.W, padx=4, pady=4)
        self.spin_hall = ttk.Spinbox(form, from_=1, to=5, width=5)
        self.spin_hall.set(1)
        self.spin_hall.grid(row=0, column=5, padx=4, pady=4)

        cols = ("filmCode", "filmTitle", "durationMin")
        self.tree_variant = ttk.Treeview(self.tab_a2, columns=cols, show="headings", height=12)
        self.tree_variant.heading("filmCode", text="Код")
        self.tree_variant.heading("filmTitle", text="Фильм в подборке")
        self.tree_variant.heading("durationMin", text="Мин.")
        self.tree_variant.pack(fill=tk.BOTH, expand=True)

        actions = ttk.Frame(self.tab_a2, padding=(0, 8, 0, 0))
        actions.pack(fill=tk.X)
        ttk.Button(actions, text="Очистить подборку", command=self.on_clear_variant).pack(side=tk.LEFT)
        ttk.Button(
            actions,
            text="Отправить заявку на сервер (Ctrl+Enter)",
            command=self.on_submit_click,
        ).pack(side=tk.RIGHT)

    def _build_tab_cases(self) -> None:
        cols = ("caseId", "version", "status", "title", "screeningDate", "sanitizedSummary")
        self.tree_cases = ttk.Treeview(self.tab_a4, columns=cols, show="headings", height=16)
        self.tree_cases.heading("caseId", text="ID дела")
        self.tree_cases.heading("version", text="Версия")
        self.tree_cases.heading("status", text="Статус")
        self.tree_cases.heading("title", text="Заголовок")
        self.tree_cases.heading("screeningDate", text="Дата старта (ISO)")
        self.tree_cases.heading("sanitizedSummary", text="Обезличенный ответ зала / итог")
        self.tree_cases.column("version", width=65, anchor=tk.CENTER)
        self.tree_cases.column("sanitizedSummary", width=280)
        self.tree_cases.pack(fill=tk.BOTH, expand=True)

    def refresh_all(self) -> None:
        try:
            self.catalog_items = self.repo.get_catalog()
            self._render_catalog()
            cases = self.repo.list_cases()
            self._render_cases(cases)
            self.status_var.set(f"Подключено к HTTP-серверу ({self.repo.client.base_url}) | Заявок: {len(cases)}")
        except ApiError as exc:
            self.status_var.set(f"Ошибка связи: {exc.message}")

    def _render_catalog(self) -> None:
        self.tree_catalog.delete(*self.tree_catalog.get_children())
        for item in self.catalog_items:
            self.tree_catalog.insert(
                "",
                tk.END,
                values=(item["filmCode"], item["filmTitle"], item["durationMin"], item["hallName"]),
            )

    def _render_variant(self) -> None:
        self.tree_variant.delete(*self.tree_variant.get_children())
        for item in self.variant_a:
            self.tree_variant.insert("", tk.END, values=(item["filmCode"], item["filmTitle"], item["durationMin"]))

    def _render_cases(self, cases: list[dict]) -> None:
        self.tree_cases.delete(*self.tree_cases.get_children())
        for c in cases:
            self.tree_cases.insert(
                "",
                tk.END,
                values=(
                    c["caseId"],
                    f"v{c['version']}",
                    c["status"],
                    c["title"],
                    c["screeningDate"],
                    c.get("sanitizedSummary", ""),
                ),
            )

    def on_add_to_variant(self) -> None:
        sel = self.tree_catalog.selection()
        if not sel:
            messagebox.showwarning("Выбор фильма", "Выберите фильм из каталога A1.")
            return
        vals = self.tree_catalog.item(sel[0], "values")
        self.variant_a.append({"filmCode": vals[0], "filmTitle": vals[1], "durationMin": int(vals[2])})
        self.pending_command_id = None  # Форма изменилась -> сгенерируется новый commandId
        self._render_variant()
        self.status_var.set(f"Фильм {vals[0]} добавлен в подборку (всего: {len(self.variant_a)}).")

    def on_clear_variant(self) -> None:
        self.variant_a.clear()
        self.pending_command_id = None
        self._render_variant()

    def on_submit_click(self) -> None:
        if not self.variant_a:
            messagebox.showerror("Ошибка валидации", "Добавьте хотя бы один фильм в подборку перед отправкой.")
            return

        if not self.pending_command_id:
            self.pending_command_id = self.repo.client.new_command_id()

        try:
            res = self.repo.submit_case(
                title=self.entry_title.get().strip(),
                screening_date_iso=self.entry_date.get().strip(),
                items=self.variant_a,
                hall_id=int(self.spin_hall.get()),
                command_id=self.pending_command_id,
            )
            self.pending_command_id = None
            self.variant_a.clear()
            self._render_variant()
            self.refresh_all()
            self.notebook.select(self.tab_a4)
            messagebox.showinfo(
                "Заявка создана",
                f"Заявка зарегистрирована на сервере:\nID: {res['caseId']}\nВерсия: v{res['version']}\nСтатус: {res['status']}",
            )
        except ApiError as exc:
            # Ввод в форме и pending_command_id сохраняются для идемпотентного повтора (Ф-24, Ф-25)
            self.status_var.set(f"Ошибка отправки ({exc.code}): {exc.message}")
            messagebox.showerror(
                "Ошибка сервера",
                f"{exc.message}\n\nВведённые данные и ключ commandId сохранены для повторной отправки.",
            )


def run_app() -> None:
    app = CuratorMainWindow()
    app.mainloop()
