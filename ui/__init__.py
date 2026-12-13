"""TUI на Textual: главный экран и вспомогательные модули.

Структура пакета:
  app.py         — RobloxFixApp: только компоновка экрана и маршрутизация;
  menu.py        — главное меню;
  theme.py       — палитра и подписи вердиктов;
  pickers.py     — системные диалоги выбора папки/файла;
  log_handler.py — запись logging в RichLog;
  dialogs/       — модальные подтверждения, предупреждения, ввод числа;
  screens/       — настройки и просмотр лога;
  review/        — список с флажками и экран проверки перед удалением;
  actions/       — фоновые операции: старт, очистка, установка, удаление.
"""
from __future__ import annotations

from .app import RobloxFixApp

__all__ = ["RobloxFixApp"]
