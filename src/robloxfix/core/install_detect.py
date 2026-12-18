import os
import string
from pathlib import Path
from typing import List, Tuple

ROBLOX_EXE = "RobloxPlayerBeta.exe"


def get_logical_drives() -> List[str]:
    """Возвращает список доступных букв дисков (C, D, E, ...)."""
    drives = []
    for letter in string.ascii_uppercase:
        if os.path.exists(f"{letter}:\\"):
            drives.append(letter)
    return drives


def _check_registry() -> List[str]:
    """Проверяет ключи реестра Roblox. Возвращает найденные ключи."""
    found: List[str] = []
    try:
        import winreg
    except ImportError:
        return found

    keys = [
        ("HKCU", winreg.HKEY_CURRENT_USER, r"Software\Roblox"),
        ("HKLM", winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Roblox"),
        ("HKLM", winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Roblox"),
        ("HKCU", winreg.HKEY_CURRENT_USER,
         r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Roblox"),
        ("HKLM", winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Roblox"),
        ("HKLM", winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Roblox"),
    ]
    for hive_name, hive, subkey in keys:
        try:
            with winreg.OpenKey(hive, subkey):
                found.append(f"{hive_name}\\{subkey}")
        except (FileNotFoundError, PermissionError, OSError):
            pass
    return found


def _looks_like_roblox_install(path: Path) -> bool:
    """Проверяет, что папка похожа на установку Roblox-клиента."""
    if not path.exists() or not path.is_dir():
        return False
    # exe прямо в папке
    if (path / ROBLOX_EXE).exists():
        return True
    # в подпапке Versions (классика / новый плоский)
    versions = path / "Versions"
    if versions.exists() and versions.is_dir():
        try:
            if (versions / ROBLOX_EXE).exists():
                return True
            for sub in versions.iterdir():
                if sub.is_dir() and (sub / ROBLOX_EXE).exists():
                    return True
        except (PermissionError, OSError):
            pass
    return False


def _dir_has_content(path: Path) -> bool:
    try:
        if not path.exists() or not path.is_dir():
            return False
        return any(path.iterdir())
    except (PermissionError, OSError):
        return False


def detect_installed_roblox() -> List[Tuple[str, str]]:
    """
    Ищет следы установленного Roblox на всех дисках, в AppData и реестре.
    Возвращает список (категория, описание). Пустой список = ничего не найдено.
    """
    findings: List[Tuple[str, str]] = []

    # ---- 1. Реестр ----
    for key in _check_registry():
        findings.append(("Реестр", key))

    # ---- 2. Известные папки на КАЖДОМ диске ----
    drive_subdirs = [
        Path("Program Files (x86)") / "Roblox",
        Path("Program Files") / "Roblox",
        Path("Roblox"),                         # типичное место mklink-цели
        Path("Games") / "Roblox",
        Path("Programs") / "Roblox",
    ]
    for drive in get_logical_drives():
        root = Path(f"{drive}:/")
        for rel in drive_subdirs:
            p = root / rel
            if _looks_like_roblox_install(p):
                findings.append(("Папка (диск)", str(p)))
            elif rel.name == "Roblox" and _dir_has_content(p):
                # <диск>:\Roblox с данными, но без exe — скорее mklink-цель
                findings.append(("Папка (данные)", str(p)))

    # ---- 3. Пользовательские папки ----
    user_paths = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox",
        Path(os.environ.get("APPDATA", "")) / "Roblox",
        Path(os.environ.get("PROGRAMDATA", "")) / "Roblox",
        Path(os.environ.get("TEMP", "")) / "Roblox",
    ]
    for p in user_paths:
        # пропускаем "мусорные" пути, если env-переменная не задана
        if not p.parent or str(p.parent) in ("", "."):
            continue
        if _dir_has_content(p):
            findings.append(("Данные", str(p)))

    # ---- 4. Ручные пути + mklink-цели из settings.json ----
    try:
        from .. import settings as S
        s = S.load_settings()

        user_client = s.get("roblox_client_path")
        if user_client:
            p = Path(user_client)
            if _looks_like_roblox_install(p):
                findings.append(("Roblox (клиент)", str(p)))

        user_data = s.get("roblox_data_path")
        if user_data:
            p = Path(user_data)
            if _dir_has_content(p):
                findings.append(("Roblox (данные)", str(p)))

        for key in ("target_client", "target_data"):
            v = s.get(key)
            if v:
                p = Path(v)
                if _dir_has_content(p):
                    findings.append(("mklink-цель", str(p)))
    except Exception:
        pass

    # ---- Удаляем дубликаты ----
    seen = set()
    unique: List[Tuple[str, str]] = []
    for cat, desc in findings:
        k = (cat, desc.lower())
        if k not in seen:
            seen.add(k)
            unique.append((cat, desc))
    return unique