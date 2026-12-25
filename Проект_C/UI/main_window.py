import tkinter as tk
from tkinter import ttk, messagebox
from common.http_client import ApiError
from Проект_C.storage.repository import HallConsoleRepository


class HallConsoleMainWindow(tk.Tk):
    """Главное окно Проекта C (V2) — пульт дежурного по залу ATT-01."""

    def __init__(self, base_url: str = "http://127.0.0.1:8080"):
        super().__init__()
        self.title("Проект C — Пульт кинозала (V2 | Дежурный зала: ATT-01)")
        self.geometry("1120x700")
        self.minsize(1024, 680)

        self.repo = HallConsoleRepository(base_url=base_url)
        self.cases_cache: dict[str, dict] = {}
        self.outbox_queue: list[dict] = []

        self._build_ui()
        self.refresh_shift()

    def _build_ui(self) -> None:
        top_bar = ttk.Frame(self, padding=8)
        top_bar.pack(fill=tk.X)
        ttk.Label(
            top_bar,
            text="Пульт кинозала — Профиль: ATT-01 (Клиент-сервер V2)",
            font=("Segoe UI", 11, "bold"),
        ).pack(side=tk.LEFT)
        ttk.Button(top_bar, text="Обновить сменный лист (F5)", command=self.refresh_shift).pack(side=tk.RIGHT)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        # Вкладка C1: Сменный лист
        self.tab_c1 = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.tab_c1, text="C1: Сменный лист и управление")
        self._build_tab_shift()

        # Вкладка C4: Очередь Outbox
        self.tab_c4 = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.tab_c4, text="C4: Очередь синхронизации (Outbox)")
        self._build_tab_outbox()

        self.status_var = tk.StringVar(value="Готово")
        ttk.Label(self, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=4).pack(
            fill=tk.X, side=tk.BOTTOM
        )
        self.bind("<F5>", lambda _e: self.refresh_shift())

    def _build_tab_shift(self) -> None:
        cols = ("caseId", "version", "hallId", "screeningDate", "status", "title")
        self.tree_shift = ttk.Treeview(self.tab_c1, columns=cols, show="headings", height=13)
        self.tree_shift.heading("caseId", text="ID дела")
        self.tree_shift.heading("version", text="Версия")
        self.tree_shift.heading("hallId", text="Зал")
        self.tree_shift.heading("screeningDate", text="План старт (ISO)")
        self.tree_shift.heading("status", text="Состояние C")
        self.tree_shift.heading("title", text="Программа показа")
        self.tree_shift.column("version", width=65, anchor=tk.CENTER)
        self.tree_shift.column("hallId", width=60, anchor=tk.CENTER)
        self.tree_shift.pack(fill=tk.BOTH, expand=True)

        panel = ttk.LabelFrame(self.tab_c1, text="Экран C3 — Решение дежурного по выбранной ведомости", padding=8)
        panel.pack(fill=tk.X, pady=(8, 0))

        self.already_started_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            panel,
            text="Имитировать уже начавшийся сеанс (проверка блокировки Ф-15 -> HTTP 422)",
            variable=self.already_started_var,
        ).pack(anchor=tk.W)

        ttk.Label(panel, text="Служебное примечание зала (очищается перед отправкой в A, Ф-16):").pack(
            anchor=tk.W, pady=(4, 0)
        )
        self.entry_notes = ttk.Entry(panel)
        self.entry_notes.insert(0, "Проектор прогрет, звук 7.1 проверен")
        self.entry_notes.pack(fill=tk.X, pady=4)

        btn_row = ttk.Frame(panel)
        btn_row.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(btn_row, text="Принять неначатый в работу (IN_WORK)", command=self.on_take_in_work).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        ttk.Button(
            btn_row,
            text="Зафиксировать итог смены и отправить (COMPLETED)",
            command=self.on_complete_decision,
        ).pack(side=tk.LEFT)

    def _build_tab_outbox(self) -> None:
        cols = ("commandId", "caseId", "action", "expectedVersion")
        self.tree_outbox = ttk.Treeview(self.tab_c4, columns=cols, show="headings", height=12)
        self.tree_outbox.heading("commandId", text="Ключ идемпотентности (commandId)")
        self.tree_outbox.heading("caseId", text="ID дела")
        self.tree_outbox.heading("action", text="Действие")
        self.tree_outbox.heading("expectedVersion", text="Версия основания")
        self.tree_outbox.pack(fill=tk.BOTH, expand=True)

        ttk.Button(
            self.tab_c4,
            text="Повторить отправку очереди Outbox с теми же commandId",
            command=self.on_retry_outbox,
        ).pack(anchor=tk.E, pady=(8, 0))

    def refresh_shift(self) -> None:
        try:
            items = self.repo.list_assigned_cases()
            self.cases_cache = {c["caseId"]: c for c in items}
            self.tree_shift.delete(*self.tree_shift.get_children())
            for c in items:
                self.tree_shift.insert(
                    "",
                    tk.END,
                    iid=c["caseId"],
                    values=(c["caseId"], f"v{c['version']}", c.get("hallId", 1), c["screeningDate"], c["status"], c["title"]),
                )
            self.status_var.set(
                f"Связь с сервером активна ({self.repo.client.base_url}) | Позиций в смене: {len(items)} | Outbox: {len(self.outbox_queue)}"
            )
        except ApiError as exc:
            self.status_var.set(f"Нет связи с сервером | Очередь Outbox: {len(self.outbox_queue)} ({exc.message})")

    def _render_outbox(self) -> None:
        self.tree_outbox.delete(*self.tree_outbox.get_children())
        for cmd in self.outbox_queue:
            self.tree_outbox.insert(
                "",
                tk.END,
                values=(cmd["commandId"], cmd["caseId"], cmd["action"], f"v{cmd['expectedVersion']}"),
            )

    def on_take_in_work(self) -> None:
        sel = self.tree_shift.selection()
        if not sel:
            messagebox.showwarning("Выбор позиции", "Выберите сменную ведомость в таблице.")
            return
        case_id = sel[0]
        ver = int(self.cases_cache[case_id]["version"])
        cmd_id = self.repo.client.new_command_id()

        try:
            res = self.repo.take_in_work(case_id=case_id, expected_version=ver, command_id=cmd_id)
            self.refresh_shift()
            messagebox.showinfo("Принято в работу", f"Дело {res['caseId']} переведено в {res['status']} (v{res['version']}).")
        except ApiError as exc:
            if exc.status_code == 0:
                self.outbox_queue.append(
                    {"commandId": cmd_id, "caseId": case_id, "action": "TAKE_IN_WORK", "expectedVersion": ver}
                )
                self._render_outbox()
                messagebox.showwarning("Потеря связи", "Сервер недоступен. Команда помещена в Outbox с неизменным commandId.")
            else:
                messagebox.showerror("Ошибка", exc.message)

    def on_complete_decision(self) -> None:
        sel = self.tree_shift.selection()
        if not sel:
            messagebox.showwarning("Выбор позиции", "Выберите сменную ведомость в таблице.")
            return
        case_id = sel[0]
        ver = int(self.cases_cache[case_id]["version"])
        cmd_id = self.repo.client.new_command_id()
        notes = self.entry_notes.get().strip()
        decisions = [{"alreadyStarted": self.already_started_var.get(), "approved": True}]

        try:
            res = self.repo.complete_hall_decision(
                case_id=case_id,
                expected_version=ver,
                decisions=decisions,
                staff_notes=notes,
                command_id=cmd_id,
            )
            self.refresh_shift()
            messagebox.showinfo(
                "Решение отправлено",
                f"Статус обновлён: {res['status']} (v{res['version']}).\n"
                f"Обезличенный ответ для A: {res.get('sanitizedSummary')}",
            )
        except ApiError as exc:
            if exc.status_code == 0:
                self.outbox_queue.append(
                    {
                        "commandId": cmd_id,
                        "caseId": case_id,
                        "action": "COMPLETE",
                        "expectedVersion": ver,
                        "decisions": decisions,
                        "staffNotes": notes,
                    }
                )
                self._render_outbox()
                messagebox.showwarning("Потеря связи", "Сервер недоступен. Команда помещена в Outbox.")
            elif exc.status_code == 409:
                messagebox.showwarning("Конфликт версий (409)", exc.message)
                self.refresh_shift()
            else:
                messagebox.showerror("Отказ сервера", exc.message)

    def on_retry_outbox(self) -> None:
        if not self.outbox_queue:
            messagebox.showinfo("Outbox", "Очередь неотправленных команд пуста.")
            return
        remaining = []
        for cmd in self.outbox_queue:
            try:
                if cmd["action"] == "TAKE_IN_WORK":
                    self.repo.take_in_work(cmd["caseId"], cmd["expectedVersion"], cmd["commandId"])
                else:
                    self.repo.complete_hall_decision(
                        cmd["caseId"],
                        cmd["expectedVersion"],
                        cmd.get("decisions", []),
                        cmd.get("staffNotes", ""),
                        cmd["commandId"],
                    )
            except ApiError:
                remaining.append(cmd)
        self.outbox_queue = remaining
        self._render_outbox()
        self.refresh_shift()


def run_app() -> None:
    app = HallConsoleMainWindow()
    app.mainloop()
