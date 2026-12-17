"""Единое Python-ядро очистки кэша Roblox.

Защищены настройки пользователя (лаунчер/клиент и плеер/Studio),
залогиненность и установка/плагины. Всё остальное под
%LOCALAPPDATA%\\Roblox чистится.

Mklink/junction (учитывается на любой глубине):
- если ссылкой является сам %LOCALAPPDATA%\\Roblox — чистим содержимое
  цели, не удаляя саму ссылку и защищённые папки внутри цели;
- если ссылкой является отдельная кэш-папка/файл — снимаем только ссылку,
  не трогая её цель;
- вложенные ссылки внутри удаляемой папки тоже только отвязываются,
  цель не очищается;
- защищённые имена (LocalStorage и т.п.) не трогаем даже если это ссылка.
"""
from __future__ import annotations

import os
import stat
import time
from pathlib import Path

_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

# Защищаем (не удаляем и не перемещаем):
# - LocalStorage: RobloxCookies.dat (DPAPI-cookie сессии = логин),
#   appStorage.json (пользовательские данные/настройки приложения);
# - ClientSettings: ClientAppSettings.json (FFlags/настройки клиента-лаунчера);
# - XML-настройки в корне (GlobalBasicSettings_13.xml — настройки плеера,
#   GlobalSettings_13.xml, GlobalBasicSettings_13_Studio.xml);
# - Versions: установленные версии Roblox;
# - Plugins / InstalledPlugins: плагины Studio.
PROTECTED_DIRS = {
    "LocalStorage", "ClientSettings", "Versions", "Plugins", "InstalledPlugins",
}
PROTECTED_SUFFIXES = {".xml"}

SETTINGS_FILES = [
    "GlobalBasicSettings_13.xml",
    "GlobalSettings_13.xml",
    "GlobalBasicSettings_13_Studio.xml",
]


def _lstat_exists(p: Path) -> bool:
    """exists() у битого симлинка даёт False — смотрим lstat."""
    try:
        os.lstat(str(p))
        return True
    except OSError:
        return False


def _is_reparse(p: Path) -> bool:
    """True для симлинка/junction (ссылки), но не для обычного файла.

    У облачных плейсхолдеров (OneDrive) тоже стоит атрибут reparse, но это
    обычный файл, а не ссылка: считаем ссылкой только symlink или каталог-
    reparse (junction).
    """
    try:
        st = os.lstat(str(p))
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & _REPARSE) and stat.S_ISDIR(st.st_mode)


def _on_rm_error(func, path, _exc):
    """Совместимость со старым API (использовался shutil.rmtree)."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _unlink_reparse(p: Path) -> bool:
    """Снимает только ссылку/junction, цель не трогает."""
    for fn in (os.rmdir, os.unlink):
        try:
            fn(str(p))
            break
        except OSError:
            continue
    return not _lstat_exists(p)


def _remove_tree(p: Path) -> bool:
    """Рекурсивно удаляет p, но ссылки внутри только отвязывает.

    shutil.rmtree здесь не используется: нам важно самим проверять каждый
    элемент на reparse/junction и не заходить в цель ссылки.
    """
    if not _lstat_exists(p):
        return True
    if _is_reparse(p):
        return _unlink_reparse(p)

    try:
        is_dir = p.is_dir()
    except OSError:
        is_dir = False

    if not is_dir:
        try:
            os.chmod(str(p), stat.S_IWRITE)
            p.unlink()
            return not _lstat_exists(p)
        except OSError:
            return False

    ok = True
    try:
        with os.scandir(str(p)) as it:
            children = [Path(entry.path) for entry in it]
    except OSError:
        return False

    for child in children:
        if not _remove_tree(child):
            ok = False

    if ok:
        try:
            os.rmdir(str(p))
        except OSError:
            try:
                os.chmod(str(p), stat.S_IWRITE)
                os.rmdir(str(p))
            except OSError:
                ok = False
    return ok and not _lstat_exists(p)


def _safe_rmtree(p: Path, logger=None) -> bool:
    """Удаляет папку/файл, повторяя попытку при блокировке/read-only.

    Ссылку (symlink/junction) снимает, НЕ трогая её цель: иначе очистка
    могла бы уйти в перенесённую папку на другом диске.
    """
    if not p or not _lstat_exists(p):
        return True
    for attempt in range(4):
        if _remove_tree(Path(p)):
            return True
        if attempt < 3:
            time.sleep(0.4)
    if logger:
        logger.warning(f"[cleanup] не удалось удалить: {p}")
    return False


def _remove_or_log(p: Path, logger, dry_run: bool):
    if dry_run:
        msg = f"[dry-run] would remove: {p}"
        if logger:
            logger.info(msg)
        return
    if _safe_rmtree(p, logger) and logger:
        logger.info(f"[ok] removed: {p}")


def _is_protected_name(name: str) -> bool:
    low = name.lower()
    if low in {n.lower() for n in PROTECTED_DIRS}:
        return True
    if any(low.endswith(s) for s in PROTECTED_SUFFIXES):
        return True
    # Логин-файл защищаем даже вне LocalStorage.
    return "robloxcookies.dat" in low


def cleanup(logger=None, dry_run: bool = False):
    """Чистит кэш Roblox: всё, кроме логина, настроек и установки."""
    temp = os.environ.get("TEMP")
    if temp:
        _remove_or_log(Path(temp) / "Roblox", logger, dry_run)

    localappdata = os.environ.get("LOCALAPPDATA")
    if localappdata:
        base = Path(localappdata) / "Roblox"
        # base может быть junction: iterdir заходит в цель, а сама ссылка
        # остаётся на месте; защищённые записи внутри цели пропускаются.
        try:
            entries = list(base.iterdir()) if base.is_dir() else []
        except OSError as e:
            entries = []
            if logger:
                logger.warning(f"[cleanup] не удалось прочитать {base}: {e}")
        for entry in entries:
            if _is_protected_name(entry.name):
                continue
            _remove_or_log(entry, logger, dry_run)

    sysroot = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
    if sysroot:
        prefetch = Path(sysroot) / "Prefetch"
        if prefetch.exists():
            for f in prefetch.glob("*ROBLOX*.pf"):
                _remove_or_log(f, logger, dry_run)

    # %APPDATA%\\Roblox и %ProgramData%\\Roblox целиком не удаляем:
    # там могут быть пользовательские данные/настройки, а не только кэш.
