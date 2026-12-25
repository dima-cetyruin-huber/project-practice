from tkinter import ttk
from typing import List, Tuple


def create_treeview(parent, columns_spec: List[Tuple[str, str, int]], height: int = 12) -> ttk.Treeview:
    """Создаёт настроенную таблицу Treeview по спецификации колонок."""
    cols = [c[0] for c in columns_spec]
    tree = ttk.Treeview(parent, columns=cols, show="headings", height=height)
    for col_id, title, width in columns_spec:
        tree.heading(col_id, text=title)
        tree.column(col_id, width=width)
    return tree
