"""Обработчики изменения отдельных пунктов настроек."""
from __future__ import annotations

from functools import partial
from pathlib import Path

from ... import config
from ... import settings as S
from ..dialogs import ConfirmScreen, NumberInputScreen
from ..pickers import pick_file, pick_folder

TARGET_KEYS = {
    "s1": "installer_dir",
    "s2": "target_client",
    "s3": "target_data",
    "s4": "roblox_client_path",
    "s5": "roblox_data_path",
}

TARGET_TITLES = {
    "s1": "Папка с установщиком",
    "s2": "Целевая папка (клиент)",
    "s3": "Целевая папка (данные)",
    "s4": "Папка Roblox (клиент)",
    "s5": "Папка Roblox (данные)",
}


def _clear_cache_for(item_id: str) -> None:
    if item_id == "s4":
        config.clear_client_cache()
    elif item_id == "s5":
        config.clear_data_cache()


def _toggle(screen, s, key: str, default: bool, clear_cache=None) -> None:
    s[key] = not s.get(key, default)
    S.save_settings(s)
    if clear_cache is not None:
        clear_cache()
    screen.refresh_list()


def edit_scan_entire_c(screen, s) -> None:
    _toggle(screen, s, "scan_entire_c", True, config.clear_client_cache)


def edit_mklink_enabled(screen, s) -> None:
    _toggle(screen, s, "mklink_enabled", False)


def edit_mklink_versions(screen, s) -> None:
    _toggle(screen, s, "mklink_versions", False)


def edit_target_root(screen, s) -> None:
    f = pick_folder("Корневая папка для всех перенесённых папок",
                    s.get("target_root"))
    if f:
        S.apply_target_root(s, f)
        S.save_settings(s)
        screen.refresh_list()


def edit_versions_folder(screen, s, item_id: str) -> None:
    key = "versions_path" if item_id == "s11" else "target_versions"
    title = "Папка Versions" if item_id == "s11" else "Целевая папка Versions"
    f = pick_folder(title, s.get(key))
    if f:
        s[key] = f
        S.save_settings(s)
        screen.refresh_list()


def edit_target_folder(screen, s, item_id: str) -> None:
    key = TARGET_KEYS[item_id]
    title = TARGET_TITLES[item_id]

    def _save_value(value) -> None:
        s2 = S.load_settings()
        s2[key] = value
        S.save_settings(s2)
        _clear_cache_for(item_id)
        screen.refresh_list()

    if item_id in ("s4", "s5") and s.get(key):
        def _after_reset(reset: bool) -> None:
            if reset:
                _save_value(None)
            else:
                f = pick_folder(title, s.get(key))
                if f:
                    _save_value(f)

        screen.app.push_screen(
            ConfirmScreen(
                f"{title} уже задан: {s.get(key)}\n"
                "Сбросить на авто-обнаружение? (Нет = выбрать вручную)",
                default_no=True,
            ),
            callback=_after_reset,
        )
        return

    f = pick_folder(title, s.get(key))
    if f:
        s[key] = f
        S.save_settings(s)
        _clear_cache_for(item_id)
        screen.refresh_list()


def edit_installer(screen, s) -> None:
    f = pick_file("Выберите .exe установщик Roblox", s.get("installer_dir"))
    if f:
        s["installer_dir"] = str(Path(f).parent)
        S.save_settings(s)
        screen.refresh_list()


def edit_scan_timeout(screen, s) -> None:
    def _after(v) -> None:
        if v is not None:
            s2 = S.load_settings()
            s2["scan_timeout"] = v
            S.save_settings(s2)
            screen.refresh_list()

    screen.app.push_screen(
        NumberInputScreen("Таймаут сканирования C: (сек)",
                          s.get("scan_timeout", 300)),
        callback=_after,
    )


def edit_uninstall_scan_seconds(screen, s) -> None:
    def _after(v) -> None:
        if v is not None and v > 0:
            s2 = S.load_settings()
            s2["uninstall_scan_seconds"] = v
            S.save_settings(s2)
            screen.refresh_list()

    screen.app.push_screen(
        NumberInputScreen("Скан при удалении: секунд на диск (макс. 15)",
                          int(s.get("uninstall_scan_seconds", 10))),
        callback=_after,
    )


HANDLERS = {
    "s1": partial(edit_target_folder, item_id="s1"),
    "s2": partial(edit_target_folder, item_id="s2"),
    "s3": partial(edit_target_folder, item_id="s3"),
    "s4": partial(edit_target_folder, item_id="s4"),
    "s5": partial(edit_target_folder, item_id="s5"),
    "s6": edit_installer,
    "s7": edit_scan_timeout,
    "s8": edit_scan_entire_c,
    "s9": edit_mklink_enabled,
    "s10": edit_mklink_versions,
    "s11": partial(edit_versions_folder, item_id="s11"),
    "s12": partial(edit_versions_folder, item_id="s12"),
    "s13": edit_target_root,
    "s14": edit_uninstall_scan_seconds,
}
