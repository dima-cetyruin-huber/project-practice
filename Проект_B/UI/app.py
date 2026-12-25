import tkinter as tk
from tkinter import ttk, messagebox
from common.http_client import ApiError
from Проект_B.storage.database import PlannerDatabase


class PlannerMainWindow(tk.Tk):
    """Главное окно Проекта B (V2) — работа с единым HTTP-сервером (MECH-01 / EDIT-01)."""

    def __init__(self, base_url: str = "http://127.0.0.1:8080"):
        super().__init__()
        self.title("Проект B — Планировщик кинотеатра (Клиент-сервер V2)")
        self.geometry("1160x740")
        self.minsize(1024, 680)

        self.db = PlannerDatabase(profile="EDIT-01", base_url=base_url)
        self.cases_cache: dict[str, dict] = {}
        self.audit_offset = 0
        self.audit_limit = 25

        self._build_ui()
        self.refresh_cases()

    def _build_ui(self) -> None:
        top_bar = ttk.Frame(self, padding=8)
        top_bar.pack(fill=tk.X)

        ttk.Label(top_bar, text="Планировщик кинотеатра — Текущий профиль:", font=("Segoe UI", 10, "bold")).pack(
            side=tk.LEFT
        )
        self.profile_var = tk.StringVar(value="EDIT-01")
        combo_profile = ttk.Combobox(
            top_bar, textvariable=self.profile_var, values=["MECH-01", "EDIT-01"], state="readonly", width=12
        )
        combo_profile.pack(side=tk.LEFT, padx=8)
        combo_profile.bind("<<ComboboxSelected>>", self.on_profile_changed)

        ttk.Button(top_bar, text="Обновить входящие (F5)", command=self.refresh_cases).pack(side=tk.RIGHT)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        # Вкладка B2: Карточка и входящие
        self.tab_b2 = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.tab_b2, text="B2: Карточка и входящие")
        self._build_tab_inbox()

        # Вкладка B3: Журнал аудита
        self.tab_b3 = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.tab_b3, text="B3: Журнал и отчёты")
        self._build_tab_audit()

        # Вкладка B4: Справочники и импорт (только EDIT-01)
        self.tab_b4 = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.tab_b4, text="B4: Справочники / Импорт (EDIT-01)")
        self._build_tab_admin()

        self.status_var = tk.StringVar(value="Готово")
        ttk.Label(self, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=4).pack(
            fill=tk.X, side=tk.BOTTOM
        )
        self.bind("<F5>", lambda _e: self.refresh_cases())

    def _build_tab_inbox(self) -> None:
        cols = ("caseId", "version", "hallId", "screeningDate", "status", "title")
        self.tree_cases = ttk.Treeview(self.tab_b2, columns=cols, show="headings", height=13)
        self.tree_cases.heading("caseId", text="ID дела")
        self.tree_cases.heading("version", text="Версия")
        self.tree_cases.heading("hallId", text="Зал")
        self.tree_cases.heading("screeningDate", text="Старт (ISO)")
        self.tree_cases.heading("status", text="Статус")
        self.tree_cases.heading("title", text="Заявка куратора")
        self.tree_cases.column("version", width=65, anchor=tk.CENTER)
        self.tree_cases.column("hallId", width=60, anchor=tk.CENTER)
        self.tree_cases.pack(fill=tk.BOTH, expand=True)

        panel = ttk.LabelFrame(self.tab_b2, text="Решение по выбранной заявке (оптимистическая блокировка)", padding=8)
        panel.pack(fill=tk.X, pady=(8, 0))

        ttk.Label(panel, text="Причина возврата / отказа (обязательно для RETURN / REJECT):").pack(anchor=tk.W)
        self.entry_reason = ttk.Entry(panel)
        self.entry_reason.pack(fill=tk.X, pady=4)

        btn_row = ttk.Frame(panel)
        btn_row.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(
            btn_row,
            text="Передать в зал C (APPROVE)",
            command=lambda: self.on_review_action("APPROVE"),
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            btn_row,
            text="Вернуть на правку в A (RETURN)",
            command=lambda: self.on_review_action("RETURN"),
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            btn_row,
            text="Отклонить заявку (REJECT)",
            command=lambda: self.on_review_action("REJECT"),
        ).pack(side=tk.LEFT)

    def _build_tab_audit(self) -> None:
        cols = ("eventId", "timestamp", "caseId", "version", "actorProfile", "action", "reason")
        self.tree_audit = ttk.Treeview(self.tab_b3, columns=cols, show="headings", height=15)
        for col, title in [
            ("eventId", "ID"),
            ("timestamp", "Время"),
            ("caseId", "Дело"),
            ("version", "Версия"),
            ("actorProfile", "Роль"),
            ("action", "Операция"),
            ("reason", "Примечание"),
        ]:
            self.tree_audit.heading(col, text=title)
        self.tree_audit.column("eventId", width=50)
        self.tree_audit.column("version", width=60)
        self.tree_audit.pack(fill=tk.BOTH, expand=True)

        nav = ttk.Frame(self.tab_b3, padding=(0, 8, 0, 0))
        nav.pack(fill=tk.X)
        ttk.Button(nav, text="← Назад", command=self.on_audit_prev).pack(side=tk.LEFT)
        ttk.Button(nav, text="Вперёд →", command=self.on_audit_next).pack(side=tk.LEFT, padx=8)
        ttk.Button(nav, text="Загрузить журнал аудита", command=self.refresh_audit).pack(side=tk.RIGHT)

    def _build_tab_admin(self) -> None:
        ttk.Label(
            self.tab_b4,
            text="Административные функции редактора афиши (Ф-06, Ф-07). Для MECH-01 недоступно.",
        ).pack(anchor=tk.W, pady=(0, 8))
        self.btn_import = ttk.Button(
            self.tab_b4,
            text="Выполнить тестовый пакетный импорт афиши (POST /api/v1/import)",
            command=self.on_test_import,
        )
        self.btn_import.pack(anchor=tk.W)

    def on_profile_changed(self, _event=None) -> None:
        role = self.profile_var.get()
        self.db.set_profile(role)
        # Разграничение прав в UI (Ф-21): вкладка B4 активна только для EDIT-01
        state = "normal" if role == "EDIT-01" else "disabled"
        self.notebook.tab(self.tab_b4, state=state)
        self.btn_import.configure(state=state)
        self.status_var.set(f"Переключён профиль: {role}")

    def refresh_cases(self) -> None:
        try:
            items = self.db.list_cases()
            self.cases_cache = {c["caseId"]: c for c in items}
            self.tree_cases.delete(*self.tree_cases.get_children())
            for c in items:
                self.tree_cases.insert(
                    "",
                    tk.END,
                    iid=c["caseId"],
                    values=(c["caseId"], f"v{c['version']}", c.get("hallId", 1), c["screeningDate"], c["status"], c["title"]),
                )
            self.status_var.set(
                f"Подключено к серверу ({self.db.client.base_url}) | Профиль: {self.db.client.profile} | Заявок: {len(items)}"
            )
        except ApiError as exc:
            self.status_var.set(f"Ошибка: {exc.message}")

    def on_review_action(self, decision: str) -> None:
        sel = self.tree_cases.selection()
        if not sel:
            messagebox.showwarning("Выбор дела", "Выберите заявку в таблице входящих.")
            return
        case_id = sel[0]
        case_obj = self.cases_cache[case_id]
        expected_ver = int(case_obj["version"])
        reason = self.entry_reason.get().strip()

        try:
            res = self.db.review_case(
                case_id=case_id,
                expected_version=expected_ver,
                decision=decision,
                reason=reason,
            )
            self.entry_reason.delete(0, tk.END)
            self.refresh_cases()
            messagebox.showinfo(
                "Решение сохранено",
                f"Дело {res['caseId']} переведено в статус {res['status']} (версия v{res['version']}).",
            )
        except ApiError as exc:
            if exc.status_code == 409:
                messagebox.showwarning(
                    "Конфликт версий (409 Conflict)",
                    f"{exc.message}\nАктуальная версия на сервере: v{exc.payload.get('currentVersion')}. Список будет обновлён.",
                )
                self.refresh_cases()
            else:
                messagebox.showerror("Ошибка операции", exc.message)

    def refresh_audit(self) -> None:
        try:
            data = self.db.get_audit_page(limit=self.audit_limit, offset=self.audit_offset)
            self.tree_audit.delete(*self.tree_audit.get_children())
            for ev in data.get("items", []):
                self.tree_audit.insert(
                    "",
                    tk.END,
                    values=(
                        ev["eventId"],
                        ev["timestamp"],
                        ev["caseId"],
                        f"v{ev['version']}",
                        ev["actorProfile"],
                        ev["action"],
                        ev.get("reason", ""),
                    ),
                )
            self.status_var.set(f"Журнал аудита: показаны записи с {self.audit_offset + 1} (всего {data.get('total', 0)})")
        except ApiError as exc:
            messagebox.showerror("Ошибка журнала", exc.message)

    def on_audit_prev(self) -> None:
        self.audit_offset = max(0, self.audit_offset - self.audit_limit)
        self.refresh_audit()

    def on_audit_next(self) -> None:
        self.audit_offset += self.audit_limit
        self.refresh_audit()

    def on_test_import(self) -> None:
        try:
            res = self.db.import_schedule([{"filmCode": "F-101", "hallId": 1}])
            messagebox.showinfo("Импорт выполнен", f"Импортировано позиций: {res.get('imported', 0)}")
        except ApiError as exc:
            messagebox.showerror("Ошибка доступа / импорта", exc.message)


def run_app() -> None:
    app = PlannerMainWindow()
    app.mainloop()
