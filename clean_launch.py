"""Тонкий запуск очистки кэша Roblox + запуск свежего клиента.

Только стандартная библиотека (+ модули проекта на stdlib: cleanup_core,
process_manager, cdn_check, settings). Очистка выполняется ТОЛЬКО здесь и в
cleanup_core.py; Roblox_Clean_Launch.bat — лишь обёртка, которая находит
Python и передаёт сюда аргументы/настройки.

Поддерживает:
- обычную установку и mklink/junction (см. cleanup_core);
- динамический поиск RobloxPlayerBeta.exe (Program Files / LocalAppData /
  все диски / пути из настроек), без зашитых путей;
- ожидание настоящего окна RobloxPlayerBeta и удержание консоли ещё 3 сек.
"""
from __future__ import annotations

import ctypes
import os
import string
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "clean_launch.log"

ROBLOX_EXE_NAME = "RobloxPlayerBeta.exe"
WAIT_WINDOW_SECONDS = 60
EXTRA_HOLD_SECONDS = 3


class _Logger:
    def __init__(self, hidden: bool):
        self.hidden = hidden
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self._fh = open(LOG_FILE, "a", encoding="utf-8")

    def _write(self, msg, console=True):
        line = str(msg)
        try:
            self._fh.write(line + "\n")
            self._fh.flush()
        except OSError:
            pass
        if console and not self.hidden:
            try:
                print(line, flush=True)
            except Exception:
                pass

    def info(self, msg):
        self._write(msg)

    def warning(self, msg):
        self._write(msg)

    def error(self, msg):
        self._write(msg)

    def close(self):
        try:
            self._fh.close()
        except OSError:
            pass


def _parse_args(argv):
    args = {
        "hidden": False,
        "show": False,
        "dry_run": False,
        "no_launch": False,
        "drop_exe": "",
    }
    for arg in argv:
        low = arg.lower()
        if low == "--hidden":
            args["hidden"] = True
        elif low == "--show":
            args["show"] = True
        elif low == "--dry-run":
            args["dry_run"] = True
        elif low == "--no-launch":
            args["no_launch"] = True
        elif low.endswith(".exe"):
            args["drop_exe"] = arg
    return args


def _env_flag(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def _candidate_roots():
    """Все разумные места, где может лежать Roblox (без зашитых путей)."""
    roots = []
    seen = set()

    def add(p):
        if not p:
            return
        try:
            key = os.path.normcase(os.path.normpath(str(p)))
        except Exception:
            return
        if key in seen:
            return
        seen.add(key)
        roots.append(Path(p))

    env = os.environ
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = env.get(var)
        if base:
            add(Path(base) / "Roblox" / "Versions")
            add(Path(base) / "Roblox")

    # Стандартные установки на всех присутствующих дисках.
    for letter in string.ascii_uppercase:
        drive = Path(f"{letter}:/")
        try:
            if not drive.is_dir():
                continue
        except OSError:
            continue
        for sub in ("Program Files/Roblox/Versions",
                    "Program Files (x86)/Roblox/Versions",
                    "Program Files/Roblox",
                    "Program Files (x86)/Roblox"):
            add(drive / sub)

    # Пути из настроек: versions_path, перенесённые mklink-цели и ручные пути.
    try:
        from settings import load_settings
        settings = load_settings()
    except Exception:
        settings = {}
    for key in ("versions_path", "target_versions",
                "roblox_client_path", "roblox_data_path"):
        val = settings.get(key)
        if not val:
            continue
        p = Path(val)
        add(p)
        add(p / "Versions")
        add(p.parent / "Versions")
    target_root = settings.get("target_root")
    if target_root:
        root = Path(target_root)
        add(root / "Roblox Versions")
        add(root / "Roblox Client" / "Versions")
        add(root / "Roblox Data" / "Versions")

    return roots


def find_roblox_exe(explicit: str = "", prefer_version: str = ""):
    """Ищет RobloxPlayerBeta.exe: явный путь → версия → самый свежий."""
    explicit = (explicit or "").strip().strip('"')
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p

    roots = _candidate_roots()
    prefer = (prefer_version or "").strip()
    if prefer:
        for root in roots:
            for folder in (f"version-{prefer}", prefer):
                cand = root / folder / ROBLOX_EXE_NAME
                try:
                    if cand.is_file():
                        return cand
                except OSError:
                    continue

    best = None
    for root in roots:
        candidates = [root / ROBLOX_EXE_NAME]
        try:
            if root.is_dir():
                for sub in root.iterdir():
                    candidates.append(sub / ROBLOX_EXE_NAME)
        except OSError:
            pass
        for cand in candidates:
            try:
                if not cand.is_file():
                    continue
                mtime = cand.stat().st_mtime
            except OSError:
                continue
            if best is None or mtime > best[1]:
                best = (cand, mtime)
    return best[0] if best else None


def _image_name(pid: int) -> str:
    if os.name != "nt" or not pid:
        return ""
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        kernel32.CloseHandle(handle)


def has_visible_roblox_window() -> bool:
    """Есть ли видимое окно с заголовком у процесса RobloxPlayerBeta."""
    if os.name != "nt":
        return False
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = (
        wintypes.HWND, ctypes.POINTER(wintypes.DWORD),
    )
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (WNDENUMPROC, wintypes.LPARAM)
    user32.EnumWindows.restype = wintypes.BOOL

    found = [False]
    target = ROBLOX_EXE_NAME.lower()

    def _callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindowTextLengthW(hwnd) <= 0:
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value and _image_name(pid.value).lower() == target:
            found[0] = True
            return False
        return True

    callback = WNDENUMPROC(_callback)
    user32.EnumWindows(callback, 0)
    return found[0]


def _launch(exe: Path, logger) -> bool:
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    try:
        subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True,
                         creationflags=flags)
        return True
    except OSError as e:
        logger.error(f"[error] failed to start {exe}: {e}")
        return False


def run(argv=None) -> int:
    args = _parse_args(list(sys.argv[1:] if argv is None else argv))
    hidden = bool(
        args["hidden"]
        or _env_flag("HIDDEN")
        or (_env_flag("HIDE_WINDOW") and not args["show"])
    )
    dry_run = bool(args["dry_run"] or _env_flag("DRY_RUN"))
    no_launch = bool(args["no_launch"] or _env_flag("NO_LAUNCH"))
    prefer = (os.environ.get("PREFER_VERSION") or "").strip()
    explicit = args["drop_exe"] or (os.environ.get("ROBLOX_EXE") or "").strip()

    logger = _Logger(hidden)
    try:
        logger.info("")
        logger.info(f"===== {datetime.now().strftime('%Y.%m.%d %H:%M:%S')} start =====")
        if not hidden:
            logger.info("=" * 60)
            logger.info(" Roblox cache cleanup + launch")
            logger.info("=" * 60)

        # 1. Закрываем Roblox, чтобы освободить кэш.
        if dry_run:
            logger.info("[dry-run] would kill Roblox processes")
        else:
            from process_manager import ProcessManager
            try:
                pm = ProcessManager(logger)
                pm.kill_processes()
                still = pm.running_processes()
                if still:
                    logger.warning(
                        f"[warn] Roblox processes still running: {', '.join(still)}")
            except Exception as e:
                logger.warning(f"[warn] process manager error: {e}")

        # 2. Чистим кэш (единое Python-ядро).
        from cleanup_core import cleanup
        cleanup(logger, dry_run=dry_run)

        # 3. Ищем RobloxPlayerBeta.exe.
        exe = None
        explicit_clean = explicit.strip().strip('"')
        if explicit_clean:
            p = Path(explicit_clean)
            if p.is_file():
                exe = p
            else:
                logger.warning(f"[warn] ROBLOX_EXE not found: {explicit_clean}")
        if exe is None:
            exe = find_roblox_exe("", prefer)
        if exe is None:
            logger.error("[error] RobloxPlayerBeta.exe not found")
            return 2

        logger.info(f'[roblox] "{exe}"')
        if not hidden:
            logger.info(f'  [ok] Roblox: "{exe}"')

        if dry_run:
            logger.info("[dry-run] would launch Roblox")
            if not hidden:
                logger.info("  [dry-run] launch skipped")
            return 0
        if no_launch:
            logger.info("[no-launch] launch skipped")
            return 0

        # 4. Проверяем CDN настроек (не блокирует запуск при неудаче).
        if not hidden:
            logger.info("  [cdn] checking Roblox settings CDN...")
        from cdn_check import check_cdn
        check_cdn(logger, attempts=3, timeout=6)

        # 5. Запускаем и ждём настоящее окно Roblox, потом держим 3 сек.
        if not _launch(exe, logger):
            return 1

        deadline = time.monotonic() + WAIT_WINDOW_SECONDS
        while time.monotonic() < deadline:
            if has_visible_roblox_window():
                time.sleep(EXTRA_HOLD_SECONDS)
                logger.info("[done] Roblox launched, window visible")
                if not hidden:
                    logger.info("  [ok] Roblox launched")
                return 0
            time.sleep(0.5)

        logger.error("[error] Roblox window did not appear, see log")
        if not hidden:
            logger.error(f'  [error] Roblox window did not appear. Log: "{LOG_FILE}"')
        return 1
    finally:
        logger.close()


def main():
    sys.exit(run())


if __name__ == "__main__":
    main()
