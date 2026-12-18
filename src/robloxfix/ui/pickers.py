"""Системные диалоги выбора папки и файла (tkinter поверх TUI)."""
from __future__ import annotations


def pick_folder(title: str = "Выберите папку", initial: str | None = None):
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        r = filedialog.askdirectory(title=title, initialdir=initial or "")
        root.destroy()
        return r or None
    except Exception:
        return None


def pick_file(title: str = "Выберите файл", initial: str | None = None):
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        r = filedialog.askopenfilename(
            title=title,
            initialdir=initial or "",
            filetypes=[("Executable", "*.exe"), ("All files", "*.*")],
        )
        root.destroy()
        return r or None
    except Exception:
        return None
