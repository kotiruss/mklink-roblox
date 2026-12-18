"""Главный экран TUI: меню, живой лог, статус.

Вся тяжёлая логика вынесена в подпакеты и подключается как миксины:
  * actions/  — фоновые операции (очистка, установка, удаление);
  * screens/  — полноэкранные настройки и лог;
  * review/   — экран проверки перед удалением;
  * dialogs/  — модальные диалоги;
  * theme.py, pickers.py, menu.py, log_handler.py — вспомогательные мелочи.
"""
from __future__ import annotations

import logging

from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import Footer, Header, ListView, RichLog, Static

from ..core.logger import detach_console_handlers

from .actions import (
    AppHelperMixin,
    CleanupActions,
    InstallActions,
    StartupActions,
    UninstallActions,
)
from .log_handler import AppLogHandler
from .menu import MENU_ACTIONS, build_menu
from .screens import LogScreen, SettingsScreen


class RobloxFixApp(
    StartupActions,
    CleanupActions,
    InstallActions,
    UninstallActions,
    AppHelperMixin,
    App,
):
    CSS_PATH = "app.tcss"

    BINDINGS = [
        Binding("c", "cleanup", "Очистка"),
        Binding("m", "cleanup_mklink", "Очистка+mklink"),
        Binding("i", "install", "Установить"),
        Binding("u", "uninstall", "Удалить"),
        Binding("s", "settings", "Настройки"),
        Binding("l", "log", "Лог"),
        Binding("q", "quit", "Выход"),
    ]

    def __init__(self, logger, settings, run_fix_fn,
                 run_install_fn, run_uninstall_fn):
        super().__init__()
        self.logger = logger
        self.settings = settings
        self.run_fix_fn = run_fix_fn
        self.run_install_fn = run_install_fn
        self.run_uninstall_fn = run_uninstall_fn
        self.busy = False
        self._downloading = False
        self._uninstall_cancelled = False
        self._log_handler = None

    # ---------- compose ----------
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield build_menu(self.settings)
        yield RichLog(id="live-log", max_lines=200, markup=True)
        yield Static("Готово. ↑/↓ — выбор, Enter — действие, или клик мышью.",
                     id="status")
        yield Footer()

    # ---------- mount ----------
    def on_mount(self):
        detach_console_handlers(self.logger)
        self._log_handler = AppLogHandler(self)
        self._log_handler.setLevel(logging.INFO)   # DEBUG — только в файл
        self._log_handler.setFormatter(
            logging.Formatter('[%(levelname)s] %(message)s'))
        self.logger.addHandler(self._log_handler)
        self._start_startup_download()

    def on_unmount(self):
        if self._log_handler:
            self.logger.removeHandler(self._log_handler)
            self._log_handler = None

    # ---------- меню ----------
    @on(ListView.Selected)
    def _on_list_selected(self, event: ListView.Selected) -> None:
        action = MENU_ACTIONS.get(event.item.id)
        if action:
            getattr(self, action)()

    # ---------- настройки / лог / выход ----------
    def action_settings(self):
        if self.busy:
            self._update_status("Дождитесь окончания операции", "yellow")
            return
        self.push_screen(SettingsScreen())

    def action_log(self):
        if self.busy:
            self._update_status("Дождитесь окончания операции", "yellow")
            return
        self.push_screen(LogScreen())

    def action_quit(self):
        if self.busy:
            self._update_status(
                "Идёт операция. Дождитесь завершения или закройте окно.",
                "yellow",
            )
            return
        self.exit()
