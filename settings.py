import json
import os
from pathlib import Path
from typing import Any, Dict

SETTINGS_FILE = Path(__file__).parent / "settings.json"

# Папка с установщиком по умолчанию — внутри проекта
DEFAULT_INSTALLER_DIR = str(Path(__file__).parent / "install_roblox")

# Единый корень на диске D: — все перенесённые mklink-ом папки лежат внутри него:
#   D:/games/Roblox/Roblox Client
#   D:/games/Roblox/Roblox Data
#   D:/games/Roblox/Roblox Versions
DEFAULT_TARGET_ROOT = "D:/games/Roblox"
SUBDIR_CLIENT = "Roblox Client"
SUBDIR_DATA = "Roblox Data"
SUBDIR_VERSIONS = "Roblox Versions"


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
    "versions_path": "C:/Program Files (x86)/Roblox/Versions",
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
            # (например, нет D:), переносим корень на диск проекта.
            try:
                tr = result.get("target_root")
                if tr and not os.path.exists(str(Path(tr).drive) + "\\\\"):
                    proj_drive = Path(__file__).resolve().drive or "C:"
                    result["target_root"] = f"{proj_drive}/games/Roblox"
                    result.update(derive_targets(result["target_root"]))
            except Exception:
                pass

            return result
        except (json.JSONDecodeError, OSError):
            pass
    return DEFAULT_SETTINGS.copy()


def save_settings(settings: Dict[str, Any]) -> None:
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)