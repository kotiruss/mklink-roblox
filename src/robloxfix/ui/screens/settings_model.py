"""Данные для списка настроек: определения пунктов и поиск установщика."""
from __future__ import annotations

from pathlib import Path
from typing import List, NamedTuple


class SettingItem(NamedTuple):
    """Элемент списка настроек: заголовок секции или сам параметр."""
    kind: str  # "header" | "setting"
    id: str
    text: str


def find_installer(s):
    d = s.get("installer_dir") or ""
    if not d:
        return None
    p = Path(d)
    if not p.exists():
        return None
    for exe in p.glob("*.exe"):
        n = exe.name.lower()
        if "roblox" in n and "launcher" not in n:
            return exe
    return None


def _header(id_: str, text: str) -> SettingItem:
    return SettingItem("header", id_, f"── {text} ──")


def _setting(id_: str, text: str) -> SettingItem:
    return SettingItem("setting", id_, text)


def build_items(s) -> List[SettingItem]:
    """Элементы списка настроек в порядке отображения, с заголовками секций."""
    installer = find_installer(s)
    inst_str = installer.name if installer else "(нет — будет скачан при старте)"
    return [
        _header("h_paths", "📁 Пути и директории"),
        _setting("s1", f"Папка установщика:  {s.get('installer_dir', '')}"),
        _setting("s2", f"Целевая папка клиента:  {s.get('target_client', '')}"),
        _setting("s3", f"Целевая папка данных:  {s.get('target_data', '')}"),
        _setting("s4", f"Путь Roblox клиента:  {s.get('roblox_client_path') or '(авто)'}"),
        _setting("s5", f"Путь Roblox данных:  {s.get('roblox_data_path') or '(авто)'}"),
        _setting("s6", f"Установщик в папке:  {inst_str}"),
        _setting("s11", f"Папка Versions:  {s.get('versions_path', '')}"),
        _setting("s12", f"Целевая папка Versions:  {s.get('target_versions', '')}"),
        _setting("s13", f"Корневая папка (всё внутри):  {s.get('target_root', '')}"),

        _header("h_scan", "🔍 Сканирование и поиск"),
        _setting("s7", f"Таймаут сканирования:  {s.get('scan_timeout', 300)} сек"),
        _setting("s8", f"Сканировать весь C:  {'Да' if s.get('scan_entire_c', True) else 'Нет'}"),
        _setting("s14", f"Скан при удалении:  {s.get('uninstall_scan_seconds', 10)} сек/диск (макс. 15)"),

        _header("h_mklink", "🔗 Символические связи (mklink)"),
        _setting("s9", f"mklink по умолчанию:  {'ВКЛ' if s.get('mklink_enabled', False) else 'ВЫКЛ'}"),
        _setting("s10", f"mklink для Versions:  {'ВКЛ' if s.get('mklink_versions', True) else 'ВЫКЛ'}"),
    ]
