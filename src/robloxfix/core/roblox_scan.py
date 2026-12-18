"""
Поиск следов Roblox: рекурсивно по всем ЛОКАЛЬНЫМ дискам + реестр (значения!) +
все профили пользователей + разбор mklink/junction.

МОДУЛЬ НИЧЕГО НЕ УДАЛЯЕТ. Отдаёт кандидатов с "уликами" (evidence),
решение принимает safety.classify() и пользователь.
"""
from __future__ import annotations

import ctypes
import os
import re
import stat
import string
import time
from collections import deque
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

NAME_TOKENS = ("roblox", "rbx", "rblx")
CLIENT_EXE = {"robloxplayerbeta.exe", "robloxstudiobeta.exe", "robloxplayerbeacon.exe"}
INSTALLER_EXE = {"robloxplayerinstaller.exe", "robloxplayerlauncher.exe"}
DATA_FILES = {"clientappsettings.json", "globalbasicsettings_13.xml",
              "globalsettings_13.xml"}
DATA_DIRS = {"downloads", "http", "clientsettings", "localstorage", "crashpad",
             "otapatchbackups", "rbx-storage", "platformcontent"}
USER_CONTENT_EXT = (".rbxl", ".rbxlx", ".rbxm", ".rbxmx")
MARKER_FILES = CLIENT_EXE | INSTALLER_EXE | DATA_FILES
STRONG_EVIDENCE = {"exe", "versions", "client_layout", "data_layout"}

# Глубокий скан — только дополнение к известным путям/реестру/профилям.
# Долгий скан на весь диск вешает экран «Полное удаление» на минуты.
DEFAULT_SECONDS_PER_DRIVE = 10.0
MAX_SECONDS_PER_DRIVE = 15.0

# внутрь НЕ спускаемся (наличие фиксируем отдельными пробами)
SKIP_DESCEND = {
    "windows", "windows.old", "winsxs", "system32", "syswow64", "windowsapps",
    "driverstore", "$recycle.bin", "system volume information", "config.msi",
    "recovery", "boot", "efi", "$windows.~bt", "$windows.~ws", "msocache",
    "node_modules", ".git", ".hg", ".svn", "__pycache__",
    "documents and settings", "packages", "package cache",
}
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


@dataclass
class Candidate:
    path: Path
    is_link: bool = False
    link_target: Optional[Path] = None
    evidence: Set[str] = field(default_factory=set)
    sources: Set[str] = field(default_factory=set)


# ============================================================
# HELPERS
# ============================================================
def key(p: Path) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


def exists_any(p: Path) -> bool:
    """exists() у битого симлинка даёт False — смотрим lstat."""
    try:
        os.lstat(str(p))
        return True
    except OSError:
        return False


def is_link(p: Path) -> bool:
    try:
        return bool(getattr(os.lstat(str(p)), "st_file_attributes", 0) & _REPARSE)
    except OSError:
        return False


def read_target(p: Path) -> Optional[Path]:
    """Цель ссылки. Относительная цель резолвится ОТ ССЫЛКИ, не от CWD."""
    try:
        t = os.readlink(str(p))
    except (OSError, ValueError):
        return None
    for pref in ("\\\\?\\", "\\??\\"):
        if t.startswith(pref):
            t = t[len(pref):]
            break
    if not t:
        return None
    tp = Path(t)
    if not tp.is_absolute():
        tp = p.parent / tp
    return Path(os.path.normpath(str(tp)))


def has_name_token(p: Path) -> bool:
    n = p.name.lower()
    if any(t in n for t in NAME_TOKENS):
        return True
    # ...\Roblox\Versions — тоже «роблоксовое» имя
    return n == "versions" and any(t in p.parent.name.lower() for t in NAME_TOKENS)


def normalize_root(p: Path) -> Path:
    """...\Versions\version-xxx -> ...\Roblox ; ...\Versions -> ...\Roblox"""
    if p.name.lower() == "versions":
        return p.parent
    if p.parent.name.lower() == "versions":
        return p.parent.parent
    return p


def _exe_in_versions(v: Path) -> bool:
    try:
        if not v.is_dir():
            return False
        if (v / "RobloxPlayerBeta.exe").exists():
            return True
        for sub in v.iterdir():
            try:
                if sub.is_dir() and (sub / "RobloxPlayerBeta.exe").exists():
                    return True
            except OSError:
                continue
    except OSError:
        pass
    return False


def probe(p: Path) -> Set[str]:
    """Одноуровневая проверка признаков. Ничего не меняет."""
    ev: Set[str] = set()
    try:
        entries = list(os.scandir(str(p)))
    except OSError:
        return ev
    names = {e.name.lower() for e in entries}

    if names & CLIENT_EXE:
        ev.add("exe")
    if names & INSTALLER_EXE:
        ev.add("installer")
    if names & DATA_FILES:
        ev.add("settings")
    if len(names & DATA_DIRS) >= 2:
        ev.add("data_layout")
    if {"content", "shaders"} <= names:
        ev.add("client_layout")
    if _exe_in_versions(p / "Versions"):
        ev.add("versions")
    if p.name.lower() == "versions" and _exe_in_versions(p):
        ev.add("versions")
    if any(n.endswith(USER_CONTENT_EXT) for n in names):
        ev.add("user_content")
    try:
        if (p / "ClientSettings" / "ClientAppSettings.json").exists():
            ev.add("fflags")            # пользовательские настройки клиента
    except OSError:
        pass
    if has_name_token(p):
        ev.add("name")
    if "robloxcorporation.roblox" in p.name.lower():
        ev.add("uwp")
    return ev


# ============================================================
# ИСТОЧНИКИ
# ============================================================
def local_drives(include_removable: bool = False) -> List[str]:
    """Только Fixed (и опционально Removable). Сеть/CD/RAM исключены."""
    k32 = ctypes.windll.kernel32
    k32.GetLogicalDrives.restype = wintypes.DWORD
    k32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    k32.GetDriveTypeW.restype = wintypes.UINT
    mask = k32.GetLogicalDrives()
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << i):
            continue
        root = f"{letter}:\\"
        t = k32.GetDriveTypeW(root)
        if t == 3 or (include_removable and t == 2):
            out.append(root)
    return out


def user_profiles() -> List[Path]:
    """Все профили, а не только текущий (elevation меняет %LOCALAPPDATA%)."""
    out: List[Path] = []
    try:
        import winreg
        base = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    sid = winreg.EnumKey(k, i)
                except OSError:
                    continue
                try:
                    with winreg.OpenKey(k, sid) as sk:
                        v, _ = winreg.QueryValueEx(sk, "ProfileImagePath")
                    p = Path(os.path.expandvars(str(v)))
                    if p.is_dir():
                        out.append(p)
                except OSError:
                    continue
    except Exception:
        pass
    if not out:
        users = Path(os.environ.get("SystemDrive", "C:") + "/Users")
        try:
            out = [p for p in users.iterdir() if p.is_dir()]
        except OSError:
            pass
    cur = os.environ.get("USERPROFILE")
    if cur:
        cp = Path(cur)
        if cp.is_dir() and key(cp) not in {key(x) for x in out}:
            out.append(cp)
    return out


def registry_paths() -> List[Path]:
    """Читаем ЗНАЧЕНИЯ ключей Roblox — там лежат реальные пути установки."""
    out: List[Path] = []
    try:
        import winreg
    except ImportError:
        return out

    roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Roblox"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Roblox"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Roblox"),
        (winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player\shell\open\command"),
        (winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox\shell\open\command"),
        (winreg.HKEY_CURRENT_USER,
         r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Roblox"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Roblox"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Roblox"),
    ]
    path_re = re.compile(r"[A-Za-z]:\\[^\"<>|*\r\n]+")
    icon_re = re.compile(r",\s*-?\d+$")          # DisplayIcon: "...exe,0"

    def walk(hive, sub, depth=0):
        try:
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ) as k:
                info = winreg.QueryInfoKey(k)
                for i in range(info[1]):
                    try:
                        _, val, _ = winreg.EnumValue(k, i)
                    except OSError:
                        continue
                    if not isinstance(val, str):
                        continue
                    for m in path_re.findall(val):
                        s = icon_re.sub("", m.strip().rstrip("\\").strip('"'))
                        if not s:
                            continue
                        p = Path(s)
                        if p.suffix.lower() == ".exe":
                            p = p.parent
                        out.append(p)
                if depth < 2:
                    for i in range(info[0]):
                        try:
                            walk(hive, sub + "\\" + winreg.EnumKey(k, i), depth + 1)
                        except OSError:
                            continue
        except OSError:
            pass

    for hive, sub in roots:
        walk(hive, sub)
    return out


# ============================================================
# СКАН ДИСКА
# ============================================================
def scan_drive(root: str, add, seconds: float, max_depth: int) -> str:
    """
    BFS (ширина прежде глубины): при таймауте покрыты верхние уровни, а не
    одна случайная ветка. Внутрь папки с «роблоксовым» именем спускаемся,
    если сильных маркеров в ней нет — там могут лежать вложенные цели mklink
    (например, перенесённые mklink-цели внутри папок с именем Roblox).
    """
    start = time.time()
    q = deque([(root, 0)])
    status = "full"

    while q:
        if time.time() - start > seconds:
            status = "timeout"
            break
        cur, depth = q.popleft()
        try:
            entries = list(os.scandir(cur))
        except OSError:
            continue

        files = set()
        for e in entries:
            try:
                if e.is_file(follow_symlinks=False):
                    files.add(e.name.lower())
            except OSError:
                continue

        # маркерный файл прямо здесь -> установка/данные, глубже не идём
        if files & MARKER_FILES:
            add(normalize_root(Path(cur)), "scan:marker")
            continue

        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            p = Path(e.path)
            name = e.name.lower()

            if is_link(p):
                tgt = read_target(p)
                if any(t in name for t in NAME_TOKENS) or (
                        tgt and any(t in str(tgt).lower() for t in NAME_TOKENS)):
                    add(p, "scan:link")
                continue                       # внутрь ссылок НИКОГДА

            if name in SKIP_DESCEND:
                continue

            if any(t in name for t in NAME_TOKENS):
                c = add(p, "scan:name")
                strong = bool(c and (c.evidence & STRONG_EVIDENCE))
                if strong or depth >= max_depth:
                    continue                   # это установка — внутрь не идём
                q.append((e.path, depth + 1))  # имя без маркеров — смотрим внутрь
                continue

            if depth < max_depth:
                q.append((e.path, depth + 1))

    return status


def discover(settings: dict, logger=None, deep: bool = True,
               seconds_per_drive: float = DEFAULT_SECONDS_PER_DRIVE,
               max_depth: int = 6, include_removable: bool = False):
    """Возвращает (candidates, coverage). Только чтение."""
    settings = settings or {}
    cands: Dict[str, Candidate] = {}

    def add(p: Path, source: str, extra=frozenset()):
        p = Path(os.path.abspath(str(p)))
        if not exists_any(p):
            return None
        k = key(p)
        c = cands.get(k)
        if c is None:
            c = Candidate(path=p, is_link=is_link(p))
            if c.is_link:
                c.link_target = read_target(p)
            c.evidence |= probe(p)
            cands[k] = c
        c.evidence |= set(extra)
        c.sources.add(source)
        return c

    # 1. фиксированные зоны на каждом диске + все профили
    for d in local_drives(include_removable):
        for rel in ("Program Files (x86)/Roblox", "Program Files/Roblox",
                    "Roblox", "Games/Roblox", "Programs/Roblox",
                    "ProgramData/Roblox"):
            add(Path(d) / rel, "known")

    for prof in user_profiles():
        for rel in ("AppData/Local/Roblox", "AppData/Roaming/Roblox",
                    "AppData/Local/Temp/Roblox", "AppData/Local/RobloxStudio",
                    "Videos/Roblox"):
            add(prof / rel, "profile")
        try:                                   # UWP: найдём, но удалять нельзя
            for pkg in (prof / "AppData/Local/Packages").glob("ROBLOXCORPORATION.ROBLOX*"):
                add(pkg, "uwp")
        except OSError:
            pass

    # 2. реестр (значения) и настройки
    for p in registry_paths():
        add(normalize_root(p), "registry", {"registry"})
    for k in ("target_client", "target_data", "target_versions", "target_root",
              "versions_path", "roblox_client_path", "roblox_data_path"):
        v = settings.get(k)
        if v:
            # цели НЕ нормализуем: пользователь мог назвать цель "Versions"
            add(Path(v), f"settings:{k}", {"configured"})

    # 3. широкий скан
    coverage = []
    if deep:
        for d in local_drives(include_removable):
            before = len(cands)
            if logger:
                logger.info(f"[scan] {d} — сканирую (лимит {seconds_per_drive:.0f} с)...")
            st = scan_drive(d, add, seconds_per_drive, max_depth)
            coverage.append((d, st, len(cands) - before))
            if logger:
                logger.info(f"[scan] {d} {st}, найдено {len(cands) - before}")

    # 4. разбор ссылок (в т.ч. цепочек): цели — отдельные кандидаты
    pending = [c for c in cands.values() if c.is_link]
    seen = set()
    while pending:
        c = pending.pop()
        k = key(c.path)
        if k in seen:
            continue
        seen.add(k)
        if not c.link_target:
            c.evidence.add("broken_link")
            continue
        t = add(c.link_target, f"link:{c.path}", {"link_target"})
        if t is None:
            c.evidence.add("broken_link")
        elif t.is_link and key(t.path) not in seen:
            pending.append(t)

    return list(cands.values()), coverage