"""Автодобавление папки Python в пользовательский PATH.

Запускается лаунчерами RobloxFix.bat / Roblox_Clean_Launch.bat уже найденным
рабочим Python. Если папки этого Python нет в текущем PATH, она добавляется
в HKCU\\Environment\\Path (пользовательский PATH, без прав администратора),
после чего лаунчер делает один умный автоперезапуск с обновлённым PATH.

Коды выхода:
  0  — папка Python уже есть в текущем PATH, перезапуск не нужен;
  10 — PATH изменён или уже содержит папку в реестре, но не в текущем
       процессе: лаунчер должен перезапуститься;
  1  — не удалось определить/обновить PATH (лаунчер продолжит работу).

setx не используется (он обрезает PATH до 1024 символов), системный PATH
в HKLM не изменяется, существующие записи и тип значения реестра сохраняются.
"""
from __future__ import annotations

import ctypes
import os
import sys

try:
    import winreg
except ImportError:  # pragma: no cover - модуль только для Windows
    winreg = None

USER_ENV_KEY = r"Environment"
MACHINE_ENV_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
PATH_VALUE = "Path"

EXIT_OK = 0
EXIT_RESTART = 10
EXIT_ERROR = 1


def _norm_dir(path: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(str(path))))


def _normalize_entry(entry: str) -> str:
    entry = (entry or "").strip().strip('"').strip()
    if not entry:
        return ""
    try:
        entry = os.path.expandvars(entry)
    except Exception:
        pass
    try:
        return _norm_dir(entry)
    except Exception:
        return ""


def is_dir_in_path(path_value, folder: str) -> bool:
    """Есть ли папка среди записей PATH (без учёта регистра/слэшей/кавычек)."""
    target = _norm_dir(folder)
    for part in str(path_value or "").split(";"):
        norm = _normalize_entry(part)
        if norm and norm == target:
            return True
    return False


def build_user_path_value(current_value, folder: str):
    """Возвращает (новое_значение_PATH, изменено_ли).

    Существующие записи не переписываются и не обрезаются; папка
    добавляется в конец только если её там ещё нет.
    """
    folder_clean = os.path.abspath(str(folder)).rstrip("\\/")
    raw = "" if current_value is None else str(current_value)
    if is_dir_in_path(raw, folder_clean):
        return raw, False
    if not raw.strip():
        return folder_clean, True
    if raw.endswith(";"):
        return raw + folder_clean, True
    return raw + ";" + folder_clean, True


def resolve_python_folder(exe=None) -> str:
    """Папка базового python.exe (для venv — папка базового интерпретатора)."""
    exe_path = os.path.abspath(str(exe or sys.executable))
    scripts_dir = os.path.dirname(exe_path)
    venv_dir = os.path.dirname(scripts_dir)
    cfg = os.path.join(venv_dir, "pyvenv.cfg")
    if os.path.basename(scripts_dir).lower() in ("scripts", "bin") and os.path.isfile(cfg):
        try:
            with open(cfg, "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    key, _, value = line.partition("=")
                    if key.strip().lower() == "home":
                        home = value.strip().strip('"')
                        if home:
                            cand = os.path.join(home, "python.exe")
                            if os.path.isfile(cand):
                                return os.path.dirname(os.path.abspath(cand))
        except OSError:
            pass
        base = getattr(sys, "_base_executable", None)
        if base and os.path.isfile(base):
            return os.path.dirname(os.path.abspath(base))
    return os.path.dirname(exe_path)


def _read_user_path():
    """(значение, тип) из HKCU\\Environment\\Path или (None, REG_EXPAND_SZ)."""
    if winreg is None:
        return None, None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, USER_ENV_KEY, 0,
                            winreg.KEY_READ) as key:
            value, value_type = winreg.QueryValueEx(key, PATH_VALUE)
            return value, value_type
    except OSError:
        return None, winreg.REG_EXPAND_SZ


def _read_machine_path():
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, MACHINE_ENV_KEY, 0,
            winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0),
        ) as key:
            value, _ = winreg.QueryValueEx(key, PATH_VALUE)
            return value
    except OSError:
        return None


def _write_user_path(value: str, value_type=None):
    if winreg is None:
        raise OSError("winreg unavailable")
    if value_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
        value_type = winreg.REG_EXPAND_SZ
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, USER_ENV_KEY, 0,
        winreg.KEY_READ | winreg.KEY_SET_VALUE,
    ) as key:
        winreg.SetValueEx(key, PATH_VALUE, 0, value_type, value)


def _notify_environment_change():
    """Сообщает оболочке/проводнику, что окружение изменилось (не критично)."""
    if os.name != "nt":
        return
    try:
        HWND_BROADCAST = 0xFFFF
        WM_SETTINGCHANGE = 0x001A
        SMTO_ABORTIFHUNG = 0x0002
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SendMessageTimeoutW.argtypes = (
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_wchar_p,
            ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_size_t),
        )
        user32.SendMessageTimeoutW.restype = ctypes.c_size_t
        result = ctypes.c_size_t(0)
        user32.SendMessageTimeoutW(
            HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment",
            SMTO_ABORTIFHUNG, 5000, ctypes.byref(result),
        )
    except Exception:
        pass


def ensure_user_path(exe=None, current_path=None):
    """Добавляет папку Python в пользовательский PATH при необходимости.

    Возвращает (код_выхода, папка, изменён_ли_реестр).
    """
    folder = resolve_python_folder(exe)
    if not folder or not os.path.isdir(folder):
        return EXIT_ERROR, folder, False
    current = os.environ.get("PATH") or os.environ.get("Path") or ""
    if current_path is not None:
        current = current_path
    if is_dir_in_path(current, folder):
        return EXIT_OK, folder, False

    try:
        user_value, user_type = _read_user_path()
        machine_value = _read_machine_path()
        in_user = is_dir_in_path(user_value, folder)
        in_machine = is_dir_in_path(machine_value, folder)
        changed = False
        if not in_user and not in_machine:
            new_value, changed = build_user_path_value(user_value, folder)
            if changed:
                _write_user_path(new_value, user_type)
                _notify_environment_change()
        return EXIT_RESTART, folder, changed
    except OSError as exc:
        print(f"[path] [warn] не удалось обновить PATH: {exc}")
        return EXIT_ERROR, folder, False


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    exe = os.path.abspath(sys.executable)
    if len(argv) >= 2 and argv[0] == "--exe":
        exe = argv[1]
    rc, folder, changed = ensure_user_path(exe)
    if rc == EXIT_OK:
        print(f"[path] Python уже в PATH: {folder}")
    elif rc == EXIT_RESTART:
        if changed:
            print(f"[path] Python добавлен в пользовательский PATH: {folder}")
        else:
            print(f"[path] Python есть в PATH реестра, обновляю окружение: {folder}")
    else:
        print(f"[path] [warn] не удалось добавить Python в PATH: {folder}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
