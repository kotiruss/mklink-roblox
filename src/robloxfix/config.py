import logging
import os
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

from .settings import load_settings, default_versions_path

# ============================================================
# PATHS & CLI FLAGS
# ============================================================

# resolve() — чтобы logs/ всегда были в корне проекта (рядом с main.py),
# а не относительно текущей рабочей директории или пакета.
# Файл лежит в src/robloxfix/config.py → корень проекта на два уровня выше.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOGS_DIR = PROJECT_ROOT / "logs"

AUTO_YES = "--yes" in sys.argv or "-y" in sys.argv
SKIP_NUKE = "--skip-nuke" in sys.argv
FORCE_MKLINK = "--mklink" in sys.argv
FORCE_NO_MKLINK = "--no-mklink" in sys.argv

# ============================================================
# CONSTANTS
# ============================================================

EXCLUDE_DIRS = [
    "Windows", "System32", "System", "ProgramData", "Recovery",
    "$Recycle.Bin", "System Volume Information",
]
ROBLOX_EXE = "RobloxPlayerBeta.exe"
VERSIONS_DEFAULT = default_versions_path()
_log = logging.getLogger("RobloxFix")


def _default_program_files_roblox() -> Path:
    """Roblox в Program Files на этой машине (без зашитой буквы диска)."""
    candidates = []
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
        base = os.environ.get(var)
        if base:
            candidates.append(Path(base) / "Roblox")
    for cand in candidates:
        if cand.exists():
            return cand
    if candidates:
        return candidates[0]
    sd = os.environ.get("SystemDrive") or (Path(__file__).resolve().drive or "C:")
    return Path(str(sd).rstrip("\\/") + "/Program Files/Roblox")

# ============================================================
# DETECTION CACHE
# ============================================================

_client_detected: Optional[Path] = None
_client_detected_done = False
_data_detected: Optional[Path] = None
_data_detected_done = False


def clear_client_cache():
    global _client_detected, _client_detected_done
    _client_detected = None
    _client_detected_done = False


def clear_data_cache():
    global _data_detected, _data_detected_done
    _data_detected = None
    _data_detected_done = False


# ============================================================
# ROBLOX ROOT VALIDATION
# ============================================================

def _is_roblox_root(path: Path) -> Optional[Path]:
    """
    Проверяет путь на валидную установку Roblox. Поддерживает структуры:
      A) <root>/RobloxPlayerBeta.exe                    — плоская
      B) <root>/Versions/RobloxPlayerBeta.exe           — новая плоская
      C) <root>/Versions/<version>/RobloxPlayerBeta.exe — классическая
      D) <Versions>/<version>/RobloxPlayerBeta.exe      — пользователь выбрал
                                                          саму Versions
    Всегда возвращает КОРЕНЬ для симлинка (папку Roblox, а не Versions).
    Возвращает None, если путь не похож на установку Roblox.
    """
    if not path.exists() or not path.is_dir():
        return None

    # --- exe прямо в path ---
    if (path / ROBLOX_EXE).exists():
        # path == .../Versions → симлинк на родителя
        if path.name.lower() == "versions":
            return path.parent
        # path == .../Versions/<version> → симлинк на .../Roblox
        if path.parent.name.lower() == "versions":
            return path.parent.parent
        return path

    # --- пользователь выбрал саму папку Versions ---
    if path.name.lower() == "versions":
        try:
            for sub in path.iterdir():
                if sub.is_dir() and (sub / ROBLOX_EXE).exists():
                    return path.parent
        except (PermissionError, OSError):
            pass
        return None

    # --- обычная папка Roblox: внутри Versions ---
    versions = path / "Versions"
    if versions.exists() and versions.is_dir():
        # новый плоский вариант
        if (versions / ROBLOX_EXE).exists():
            return path
        # классический вариант
        try:
            for version_dir in versions.iterdir():
                if version_dir.is_dir() and (version_dir / ROBLOX_EXE).exists():
                    return path
        except (PermissionError, OSError):
            pass

    return None


# ============================================================
# CLIENT DETECTION
# ============================================================

def _find_roblox_client_fast() -> Optional[Path]:
    """Быстрый поиск в стандартных местах + ручной путь из настроек."""
    settings = load_settings()

    # Ручной путь пользователя — приоритет
    user = settings.get("roblox_client_path")
    if user:
        r = _is_roblox_root(Path(user))
        if r:
            return r

    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox",
        Path(os.environ.get("PROGRAMFILES", "")) / "Roblox",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Roblox",
    ]
    # стандартные пути на всех дисках
    for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if not os.path.exists(f"{c}:\\"):
            continue
        for sub in ("Program Files/Roblox", "Program Files (x86)/Roblox",
                    "Program Files/Roblox/Versions", "Program Files (x86)/Roblox/Versions"):
            candidates.append(Path(f"{c}:/") / sub)
    for path in candidates:
        r = _is_roblox_root(path)
        if r:
            return r
    return None


def _find_roblox_by_scan() -> Optional[Path]:
    """
    Рекурсивный поиск RobloxPlayerBeta.exe по всему C:.
    Исключает системные папки. Учитывает таймаут из настроек.
    """
    settings = load_settings()
    timeout = settings.get("scan_timeout", 300)
    _log.info("Scanning all drives for Roblox... (may take several minutes)")
    start = time.time()

    drives = [f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
              if os.path.exists(f"{c}:\\")]

    for drive in drives:
        if time.time() - start > timeout:
            _log.warning("Scan timeout reached.")
            return None
        root = Path(drive)
        try:
            for item in root.iterdir():
                if not item.is_dir() or item.name in EXCLUDE_DIRS:
                    continue
                try:
                    for dirpath, _dirnames, filenames in os.walk(str(item)):
                        if time.time() - start > timeout:
                            _log.warning("Scan timeout reached.")
                            return None
                        if ROBLOX_EXE in filenames:
                            p = Path(dirpath)
                            r = _is_roblox_root(p) or _is_roblox_root(p.parent)
                            if r:
                                _log.info(f"Found Roblox in: {r}")
                                return r
                except (PermissionError, OSError):
                    continue
        except (PermissionError, OSError):
            continue
    return None


def detect_roblox_client(force_rescan: bool = False) -> Optional[Path]:
    """Возвращает корень установки Roblox (клиент) или None."""
    global _client_detected, _client_detected_done
    settings = load_settings()

    # Ручной путь — всегда проверяем (мог измениться)
    user = settings.get("roblox_client_path")
    if user:
        r = _is_roblox_root(Path(user))
        if r:
            return r

    if _client_detected_done and not force_rescan:
        return _client_detected

    fast = _find_roblox_client_fast()
    if fast:
        _client_detected = fast
    elif settings.get("scan_entire_c", True) or force_rescan:
        _client_detected = _find_roblox_by_scan()

    _client_detected_done = True
    return _client_detected


# ============================================================
# DATA DETECTION
# ============================================================

def detect_roblox_data(force_rescan: bool = False) -> Optional[Path]:
    """Возвращает папку данных Roblox (AppData\\Local\\Roblox) или None."""
    global _data_detected, _data_detected_done
    settings = load_settings()

    user = settings.get("roblox_data_path")
    if user and Path(user).exists():
        return Path(user)

    if _data_detected_done and not force_rescan:
        return _data_detected

    _data_detected = None
    default = Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox"
    if default.exists():
        _data_detected = default
    else:
        progdata = Path(os.environ.get("PROGRAMDATA", "")) / "Roblox"
        if progdata.exists():
            _data_detected = progdata

    _data_detected_done = True
    return _data_detected


# ============================================================
# MAPPINGS
# ============================================================

def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.normpath(str(a))) == \
           os.path.normcase(os.path.normpath(str(b)))


def get_mappings(force_refresh: bool = False) -> List[Tuple[Path, Path]]:
    """
    Возвращает список (источник, цель) на основе текущих настроек:
      1) клиент Roblox      → target_client
      2) данные Roblox      → target_data
      3) Program Files (x86)\\Roblox\\Versions → target_versions
         (если включено, папка существует и не лежит внутри уже
          переносимой папки клиента)

    Если Roblox не найден — возвращает fallback пути, чтобы preflight
    показал осмысленную ошибку, а не упал на None.
    """
    settings = load_settings()
    client = detect_roblox_client(force_refresh)
    data = detect_roblox_data(force_refresh)

    target_client = Path(settings["target_client"])
    target_data = Path(settings["target_data"])

    if client is None:
        client = _default_program_files_roblox()
    if data is None:
        data = Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox"

    mappings = [(client, target_client)]
    if not _same(data, client):          # не дублируем один и тот же источник
        mappings.append((data, target_data))

    if settings.get("mklink_versions", False):
        versions = Path(settings.get("versions_path") or VERSIONS_DEFAULT)
        target_versions = Path(settings["target_versions"])
        covered = any(_same(versions.parent, src) or _same(versions, src)
                      for src, _ in mappings)
        if versions.exists() and not covered:
            mappings.append((versions, target_versions))
        elif covered:
            _log.info(f"Versions ({versions}) уже внутри переносимой папки — "
                      "отдельный mklink не нужен.")

    return mappings
