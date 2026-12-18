"""Главное меню TUI."""
from __future__ import annotations

from textual.widgets import ListItem, ListView, Static


def build_menu(settings) -> ListView:
    mklink_default = settings.get("mklink_enabled", False)
    star_c = " ★" if not mklink_default else ""
    star_m = " ★" if mklink_default else ""
    return ListView(
        ListItem(Static(f"▶  Очистка кеша + процессов (без mklink){star_c}"), id="c"),
        ListItem(Static(f"▶  Очистка + mklink (перенос на выбранный диск){star_m}"), id="m"),
        ListItem(Static("▶  Скачать Roblox и установить"), id="i"),
        ListItem(Static("▶  Полное удаление Roblox (скан + проверка)"), id="u"),
        ListItem(Static("⚙  Настройки"), id="s"),
        ListItem(Static("📋  Просмотр лога"), id="l"),
        ListItem(Static("✖  Выход"), id="q"),
        id="menu",
    )


MENU_ACTIONS = {
    "c": "action_cleanup",
    "m": "action_cleanup_mklink",
    "i": "action_install",
    "u": "action_uninstall",
    "s": "action_settings",
    "l": "action_log",
    "q": "action_quit",
}
