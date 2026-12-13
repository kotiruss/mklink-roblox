"""Handler, транслирующий записи logging в RichLog главного экрана."""
from __future__ import annotations

import logging
import threading

from rich.text import Text
from textual.app import App
from textual.widgets import RichLog


class AppLogHandler(logging.Handler):
    def __init__(self, app: App):
        super().__init__()
        self.app = app
        self.ui_thread = threading.get_ident()

    def emit(self, record):
        try:
            msg = Text(self.format(record))      # без интерпретации [markup]
            log = self.app.query_one("#live-log", RichLog)
            if threading.get_ident() == self.ui_thread:
                log.write(msg)
            else:
                self.app.call_from_thread(log.write, msg)
        except Exception:
            pass


# прежнее приватное имя — на случай внешних ссылок
_AppLogHandler = AppLogHandler
