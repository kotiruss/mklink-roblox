import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict

# Файл лежит в src/robloxfix/settings.py → корень проекта на два уровня выше.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_FILE = PROJECT_ROOT / "settings.json"

# Папка с установщиком по умолчанию — внутри проекта
DEFAULT_INSTALLER_DIR = str(PROJECT_ROOT / "install_roblox")

SUBDIR_CLIENT = "Roblox Client"
SUBDIR_DATA = "Roblox Data"
SUBDIR_VERSIONS = "Roblox Versions"


def _system_drive() -> str:
    """Буква системного диска без учёта конкретной машины (C:, D:, ...)."""
    sd = os.environ.get("SystemDrive")
    if sd:
        return sd.rstrip(":\\/")[:1].upper() or "C"
    drive = Path(__file__).resolve().drive
    if drive:
        return drive.rstrip(":\\/")[:1].upper() or "C"
    return "C"


def _fixed_drives():
    letters = []
    try:
        import ctypes
        get_type = ctypes.windll.kernel32.GetDriveTypeW
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            root = f"{letter}:\\"
            try:
                if get_type(root) == 3 and os.path.isdir(root):  # DRIVE_FIXED
                    letters.append(letter)
            except Exception:
                continue
    except Exception:
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            if os.path.isdir(f"{letter}:\\"):
                letters.append(letter)
    return letters


def _default_target_root() -> str:
    """Корень для mklink-целей: самый свободный фиксированный диск.

    Никаких зашитых букв/путей конкретного пользователя: можно переопределить
    переменной окружения ROBLOX_TARGET_ROOT.
    """
    env = os.environ.get("ROBLOX_TARGET_ROOT")
    if env:
        return env.replace("\\", "/").rstrip("/")
    best = None
    for letter in _fixed_drives():
        try:
            free = shutil.disk_usage(f"{letter}:\\").free
        except OSError:
            continue
        if best is None or free > best[1]:
            best = (letter, free)
    drive = best[0] if best else _system_drive()
    return f"{drive}:/games/Roblox"


def default_versions_path() -> str:
    """Стандартная папка Versions на этой машине (без зашитых путей)."""
    candidates = []
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            candidates.append(Path(base) / "Roblox" / "Versions")
    for cand in candidates:
        if cand.exists():
            return cand.as_posix()
    if candidates:
        return candidates[0].as_posix()
    return f"{_system_drive()}:/Program Files/Roblox/Versions"


# Единый корень для перенесённых mklink-ом папок:
#   <root>/Roblox Client
#   <root>/Roblox Data
#   <root>/Roblox Versions
DEFAULT_TARGET_ROOT = _default_target_root()


def derive_targets(root: str) -> Dict[str, str]:
    """Из корневой папки получает пути всех трёх целей."""
    base = str(root).replace("\\", "/").rstrip("/")
    return {
        "target_client": f"{base}/{SUBDIR_CLIENT}",
        "target_data": f"{base}/{SUBDIR_DATA}",
        "target_versions": f"{base}/{SUBDIR_VERSIONS}",
    }


def apply_target_root(settings: Dict[str, Any], root: str) -> None:
    """Меняет корень и сразу пересчитывает все три целевые папки."""
    settings["target_root"] = str(root).replace("\\", "/")
    settings.update(derive_targets(root))


DEFAULT_SETTINGS: Dict[str, Any] = {
    "installer_dir": DEFAULT_INSTALLER_DIR,
    "target_root": DEFAULT_TARGET_ROOT,
    **derive_targets(DEFAULT_TARGET_ROOT),
    "roblox_client_path": None,     # None = авто
    "roblox_data_path": None,       # None = авто
    "scan_entire_c": True,
    "scan_timeout": 300,
    "mklink_enabled": False,        # mklink по умолчанию ВЫКЛЮЧЕН
    "mklink_versions": False,       # mklink для ...\\Roblox\\Versions тоже ВЫКЛЮЧЕН по умолчанию
    "versions_path": default_versions_path(),
}


def load_settings() -> Dict[str, Any]:
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            result = DEFAULT_SETTINGS.copy()
            result.update(data)
            # Самовосстановление: если сохранённый путь установщика указывает
            # на несуществующую папку (например, после переноса проекта на
            # другую машину/диск), возвращаемся к дефолтному рядом с проектом.
            inst = result.get("installer_dir")
            if inst and not Path(inst).exists():
                result["installer_dir"] = DEFAULT_INSTALLER_DIR

            # Самовосстановление корня целей: если его диск недоступен
            # (например, настроен на диск, которого нет на этой машине),
            # выбираем корень заново под текущее железо.
            try:
                tr = result.get("target_root")
                if tr and not os.path.exists(str(Path(tr).drive) + "\\"):
                    result["target_root"] = _default_target_root()
                    result.update(derive_targets(result["target_root"]))
            except Exception:
                pass

            # То же для пути Versions.
            try:
                vp = result.get("versions_path")
                if vp and not os.path.exists(str(Path(vp).drive) + "\\"):
                    result["versions_path"] = default_versions_path()
            except Exception:
                pass

            return result
        except (json.JSONDecodeError, OSError):
            pass
    return DEFAULT_SETTINGS.copy()


def save_settings(settings: Dict[str, Any]) -> None:
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
