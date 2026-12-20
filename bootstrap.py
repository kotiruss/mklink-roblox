r"""
Универсальный поиск Python 3.8+ для создания .venv.

Покрывает:
  L0. PATH / where / py launcher (py --list-paths, py -0p)
  L1. Реестр: HKLM + HKCU, KEY_WOW64_64KEY / 32KEY / default
  L2. Стандартные пути на ВСЕХ дисках:
        X:\Python3*, X:\Program Files\Python*, X:\Program Files (x86)\Python*,
        X:\Program Files\<Vendor>\Python*, X:\pypy*, X:\conda*
  L3. Third-party на ВСЕХ дисках:
        Anaconda/Miniconda, WinPython (WPy64-*), PortableApps,
        MSYS2, Cygwin, Chocolatey, Scoop, pyenv-win
  L4. Per-user: <профили>\*\AppData\Local\Programs\Python, *\anaconda3,
        *\scoop, *\.pyenv\pyenv-win, WindowsApps
  L5. Широкий scan по всем дискам (если L0-L4 не дали результата):
        глубина ≤ 4, 15 сек/диск, стоп после 5 валидных кандидатов,
        пропуск Windows/WinSxS/$Recycle.Bin/ProgramData/temp/кэши.

Junction/symlink: _add() резолвит realpath родительской папки, поэтому
ссылка и её цель считаются одним кандидатом (без дублей), а venv
создаётся с корректным home.
"""
import os
import re
import shutil
import string
import subprocess
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
VENV_DIR = PROJECT / ".venv"


def _system_drive() -> str:
    sd = os.environ.get("SystemDrive")
    if sd:
        return sd.rstrip("\\/") + os.sep
    drive = Path(__file__).resolve().drive
    if drive:
        return drive.rstrip("\\/") + os.sep
    return os.path.abspath(os.sep)

# ---- ограничения широкого скана ----
WIDE_SCAN_MAX_DEPTH = 4
WIDE_SCAN_SECONDS_PER_DRIVE = 15
WIDE_SCAN_MAX_RESULTS = 5
WIDE_SCAN_SKIP_NAMES = {
    "windows", "winsxs", "system32", "syswow64",
    "programdata",
    "$recycle.bin", "system volume information",
    "node_modules", ".git", ".hg", ".svn", "__pycache__",
    "temp", "tmp", "cache", "caches", "logs",
    "recovery", "boot", "efi",
}
WIDE_SCAN_EXE_NAMES = {"python.exe", "python3.exe", "pypy3.exe"}


# ============================================================
# VENV
# ============================================================

def venv_python():
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def venv_works():
    py = venv_python()
    if not py.exists():
        return False
    try:
        r = subprocess.run(
            [str(py), "-c",
             "import sys,venv; sys.exit(0 if sys.version_info>=(3,8) else 1)"],
            capture_output=True, timeout=15,
        )
        return r.returncode == 0
    except Exception:
        return False


# ============================================================
# HELPERS
# ============================================================

def _run(cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception:
        return None


def _is_valid_python_exe(p):
    """Отсеивает Store-stub (~0 байт) и отсутствующие файлы."""
    try:
        if not os.path.isfile(p):
            return False
        if os.path.getsize(p) < 10_000:
            return False
    except OSError:
        return False
    return True


def _add(result, seen, p):
    """
    Добавляет кандидата с резолвом junction/symlink родительской папки.
    Так ссылка и её цель дают один и тот же real path → нет дублей.
    """
    if not p:
        return
    try:
        p = os.path.abspath(str(p))
    except Exception:
        return
    if not os.path.isfile(p):
        return
    try:
        real_dir = os.path.realpath(os.path.dirname(p))
        real_p = os.path.join(real_dir, os.path.basename(p))
        if not os.path.isfile(real_p):
            real_p = p
    except Exception:
        real_p = p
    key = os.path.normcase(real_p)
    if key in seen:
        return
    seen.add(key)
    result.append(real_p)


def _all_drives():
    for letter in string.ascii_uppercase:
        if os.path.exists(f"{letter}:\\"):
            yield f"{letter}:\\"


# ============================================================
# L0: PATH / where / py launcher
# ============================================================

def from_py_launcher(result, seen):
    for cmd in (["py", "--list-paths"], ["py", "-0p"]):
        r = _run(cmd)
        if not r or r.returncode != 0:
            continue
        for line in r.stdout.splitlines():
            m = re.search(r"([A-Za-z]:\\[^\r\n]+?\.exe)", line)
            if m:
                _add(result, seen, m.group(1))


def from_path(result, seen):
    for name in ("python", "python3", "pypy3"):
        p = shutil.which(name)
        if p and _is_valid_python_exe(p):
            _add(result, seen, p)
    for name in ("python", "python3"):
        r = _run(["where", name])
        if r and r.returncode == 0:
            for line in r.stdout.splitlines():
                line = line.strip()
                if line and _is_valid_python_exe(line):
                    _add(result, seen, line)


# ============================================================
# L1: Реестр
# ============================================================

def from_registry(result, seen):
    try:
        import winreg
    except ImportError:
        return

    hives = [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]
    views = [0]
    if hasattr(winreg, "KEY_WOW64_64KEY"):
        views = [winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY, 0]

    subkeys = [
        r"SOFTWARE\Python\PythonCore",
        r"SOFTWARE\WOW6432Node\Python\PythonCore",
        r"SOFTWARE\Python\ContinuumAnalytics",
    ]

    for hive in hives:
        for view in views:
            for subkey in subkeys:
                try:
                    with winreg.OpenKey(hive, subkey, 0,
                                        winreg.KEY_READ | view) as k:
                        i = 0
                        while True:
                            try:
                                vname = winreg.EnumKey(k, i)
                                i += 1
                            except OSError:
                                break
                            try:
                                with winreg.OpenKey(k,
                                                    vname + r"\InstallPath") as ik:
                                    for val in ("", "ExecutablePath"):
                                        try:
                                            path, _ = winreg.QueryValueEx(ik, val)
                                        except OSError:
                                            continue
                                        if val == "":
                                            _add(result, seen,
                                                 os.path.join(path, "python.exe"))
                                        else:
                                            _add(result, seen, path)
                            except OSError:
                                pass
                except OSError:
                    pass


# ============================================================
# L2: Стандартные пути на ВСЕХ дисках
# ============================================================

def from_standard_dirs_all_drives(result, seen):
    for drive in _all_drives():
        for sub in ("Program Files", "Program Files (x86)", ""):
            base = Path(drive) / sub if sub else Path(drive)
            if not base.exists():
                continue
            try:
                for entry in base.iterdir():
                    if not entry.is_dir():
                        continue
                    n = entry.name.lower()
                    if not (n.startswith("python") or n.startswith("pypy")
                            or n.startswith("conda")):
                        continue
                    for exe in ("python.exe", "python3.exe", "pypy3.exe"):
                        p = entry / exe
                        if _is_valid_python_exe(str(p)):
                            _add(result, seen, p)

                # глубина 2 для Program Files (напр. "Vendor\Python312")
                if sub:
                    skip_vendors = ("microsoft", "windows", "common",
                                    "internet explorer", "google", "adobe",
                                    "mozilla", "nvidia", "intel", "amd")
                    for entry in base.iterdir():
                        if not entry.is_dir():
                            continue
                        if entry.name.lower().startswith(skip_vendors):
                            continue
                        try:
                            for sub2 in entry.iterdir():
                                if not sub2.is_dir():
                                    continue
                                n2 = sub2.name.lower()
                                if not (n2.startswith("python")
                                        or n2.startswith("pypy")
                                        or n2.startswith("conda")
                                        or n2.startswith("anaconda")
                                        or n2.startswith("miniconda")):
                                    continue
                                for exe in ("python.exe", "python3.exe",
                                            "pypy3.exe"):
                                    p = sub2 / exe
                                    if _is_valid_python_exe(str(p)):
                                        _add(result, seen, p)
                        except (PermissionError, OSError):
                            pass
            except (PermissionError, OSError):
                pass


# ============================================================
# L3: Third-party на ВСЕХ дисках
# ============================================================

def from_third_party_all_drives(result, seen):
    env = os.environ
    home = Path(env.get("USERPROFILE") or os.path.join(_system_drive(), "Users", "Public"))
    pd = Path(env.get("PROGRAMDATA") or os.path.join(_system_drive(), "ProgramData"))
    pyenv_root_env = env.get("PYENV_ROOT") or env.get("PYENV")
    pyenv_root = Path(pyenv_root_env) if pyenv_root_env else (home / ".pyenv")

    for drive in _all_drives():
        root = Path(drive)

        # Anaconda / Miniconda
        for name in ("Anaconda3", "anaconda3", "Miniconda3", "miniconda3"):
            base = root / name
            for exe in ("python.exe", "python3.exe"):
                _add(result, seen, base / exe)

        # WinPython / WPy64 (портатив)
        try:
            for entry in root.glob("WinPython*"):
                for exe in ("python.exe", "python3.exe"):
                    _add(result, seen, entry / exe)
            for entry in root.glob("WPy64*"):
                for exe in ("python.exe", "python3.exe"):
                    _add(result, seen, entry / exe)
        except (PermissionError, OSError):
            pass

        # PortableApps
        _add(result, seen, root / "PortableApps" / "PythonPortable"
             / "App" / "Python" / "python.exe")

        # Chocolatey
        _add(result, seen, root / "ProgramData" / "chocolatey" / "bin"
             / "python.exe")
        _add(result, seen, root / "chocolatey" / "bin" / "python.exe")
        try:
            choco = root / "ProgramData" / "chocolatey" / "lib"
            if choco.exists():
                for entry in choco.iterdir():
                    if not entry.name.lower().startswith("python"):
                        continue
                    for exe in ("python.exe", "python3.exe"):
                        _add(result, seen, entry / "tools" / exe)
        except (PermissionError, OSError):
            pass

        # MSYS2
        for sub in ("msys64/mingw64/bin", "msys64/mingw32/bin",
                    "msys64/usr/bin"):
            _add(result, seen, root / sub / "python3.exe")

        # Cygwin
        for sub in ("cygwin64/bin", "cygwin/bin"):
            _add(result, seen, root / sub / "python3.exe")

    # Scoop (per-user)
    for exe in ("python.exe", "python3.exe"):
        _add(result, seen, home / "scoop" / "shims" / exe)
    try:
        scoop_apps = home / "scoop" / "apps"
        if scoop_apps.exists():
            for app in scoop_apps.iterdir():
                if not app.name.lower().startswith("python"):
                    continue
                cur = app / "current"
                for exe in ("python.exe", "python3.exe"):
                    _add(result, seen, cur / exe)
    except (PermissionError, OSError):
        pass

    # pyenv-win (вариант с PYENV_ROOT или ~/.pyenv)
    try:
        if pyenv_root.exists():
            for cand in pyenv_root.rglob("versions"):
                if not cand.is_dir():
                    continue
                for vdir in cand.iterdir():
                    if not vdir.is_dir():
                        continue
                    for exe in ("python.exe", "python3.exe"):
                        _add(result, seen, vdir / exe)
    except (PermissionError, OSError):
        pass
    # pyenv-win в ProgramData
    try:
        pd_versions = pd / "pyenv-win" / "versions"
        if pd_versions.exists():
            for vdir in pd_versions.iterdir():
                for exe in ("python.exe", "python3.exe"):
                    _add(result, seen, vdir / exe)
    except (PermissionError, OSError):
        pass


# ============================================================
# L4: Per-user всех пользователей + WindowsApps
# ============================================================

def from_users(result, seen):
    users_root = Path(os.path.join(_system_drive(), "Users"))
    if not users_root.exists():
        return
    try:
        for user_dir in users_root.iterdir():
            if not user_dir.is_dir():
                continue
            targets = [
                user_dir / "AppData" / "Local" / "Programs" / "Python",
                user_dir / "AppData" / "Local" / "Python",
                user_dir / "anaconda3",
                user_dir / "miniconda3",
                user_dir / "scoop" / "apps" / "python",
                user_dir / ".pyenv" / "pyenv-win" / "versions",
            ]
            for sub in targets:
                if not sub.exists():
                    continue
                try:
                    for entry in sub.iterdir():
                        if not entry.is_dir():
                            continue
                        for exe in ("python.exe", "python3.exe", "pypy3.exe"):
                            p = entry / exe
                            if _is_valid_python_exe(str(p)):
                                _add(result, seen, p)
                except (PermissionError, OSError):
                    pass
    except (PermissionError, OSError):
        pass


def from_windows_apps(result, seen):
    p = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps"
    if not p.exists():
        return
    try:
        for entry in p.iterdir():
            n = entry.name.lower()
            if n.startswith(("python", "pypy")) and n.endswith(".exe"):
                if _is_valid_python_exe(str(entry)):
                    _add(result, seen, entry)
    except (PermissionError, OSError):
        pass


# ============================================================
# L5: Широкий scan по всем дискам (последний рубеж)
# ============================================================

def from_wide_scan(result, seen):
    total_found = 0
    for drive in _all_drives():
        if total_found >= WIDE_SCAN_MAX_RESULTS:
            break
        print(f"[bootstrap]   wide-scan: {drive}")
        start = time.time()
        stack = [(drive, 0)]  # (path, depth)
        while stack:
            if time.time() - start > WIDE_SCAN_SECONDS_PER_DRIVE:
                print(f"[bootstrap]   wide-scan timeout on {drive}")
                break
            if total_found >= WIDE_SCAN_MAX_RESULTS:
                break
            current, depth = stack.pop()
            if depth > WIDE_SCAN_MAX_DEPTH:
                continue
            try:
                entries = list(os.scandir(current))
            except (PermissionError, OSError):
                continue
            for entry in entries:
                try:
                    if entry.is_file(follow_symlinks=False):
                        if entry.name.lower() in WIDE_SCAN_EXE_NAMES:
                            if _is_valid_python_exe(entry.path):
                                before = len(result)
                                _add(result, seen, entry.path)
                                if len(result) > before:
                                    total_found += 1
                    elif entry.is_dir(follow_symlinks=False):
                        if entry.name.lower() in WIDE_SCAN_SKIP_NAMES:
                            continue
                        if depth < WIDE_SCAN_MAX_DEPTH:
                            stack.append((entry.path, depth + 1))
                except (PermissionError, OSError):
                    continue


# ============================================================
# PROBE / CREATE
# ============================================================

def probe(path):
    try:
        r = subprocess.run(
            [path, "-c",
             "import sys;print('{}.{}.{}'.format(*sys.version_info[:3]));"
             "sys.exit(0 if sys.version_info>=(3,8) else 1)"],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode != 0:
            return False, f"rc={r.returncode}"
        out = r.stdout.strip()
        if not re.match(r"^\d+\.\d+\.\d+$", out):
            return False, "bad output"
        r = subprocess.run([path, "-c", "import venv"],
                           capture_output=True, timeout=10)
        if r.returncode != 0:
            return False, "no venv"
        return True, out
    except subprocess.TimeoutExpired:
        return False, "timeout"
    except Exception as e:
        return False, f"error: {e}"


def create_venv(path):
    try:
        r = subprocess.run([path, "-m", "venv", str(VENV_DIR)],
                           capture_output=True, timeout=300)
        if r.returncode != 0:
            err = (r.stderr or b"").decode("utf-8", "ignore")[:300]
            return False, err or "unknown"
    except Exception as e:
        return False, str(e)
    return True, ""


def try_candidates(candidates):
    for path in candidates:
        print(f"[bootstrap] {path}")
        ok, info = probe(path)
        if not ok:
            print(f"[bootstrap]   skip: {info}")
            continue
        print(f"[bootstrap]   Python {info}")
        ok, err = create_venv(path)
        if ok:
            print(f"[bootstrap] [OK] venv создан через: {path}")
            return True
        print(f"[bootstrap]   skip: {err}")
        if VENV_DIR.exists():
            shutil.rmtree(VENV_DIR, ignore_errors=True)
    return False


# ============================================================
# MAIN
# ============================================================

def main():
    print(f"[bootstrap] project: {PROJECT}")
    print(f"[bootstrap] venv:    {VENV_DIR}")

    if venv_works():
        print("[bootstrap] [OK] venv уже работает")
        return 0

    if VENV_DIR.exists():
        print("[bootstrap] битый venv, удаляю...")
        shutil.rmtree(VENV_DIR, ignore_errors=True)

    candidates, seen = [], set()

    print("[bootstrap] быстрый поиск (PATH/реестр/все диски/third-party)...")
    from_py_launcher(candidates, seen)
    from_path(candidates, seen)
    from_registry(candidates, seen)
    from_standard_dirs_all_drives(candidates, seen)
    from_third_party_all_drives(candidates, seen)
    from_users(candidates, seen)
    from_windows_apps(candidates, seen)
    print(f"[bootstrap] быстрых кандидатов: {len(candidates)}")

    if try_candidates(candidates):
        return 0

    print("[bootstrap] быстрый поиск не дал результата, широкий scan по всем дискам...")
    from_wide_scan(candidates, seen)
    print(f"[bootstrap] всего кандидатов после scan: {len(candidates)}")

    if try_candidates(candidates):
        return 0

    print()
    print("[bootstrap] [ERROR] Python 3.8+ не найден.")
    print("[bootstrap] Установите Python 3.8+ с https://www.python.org/downloads/")
    print("[bootstrap] Отметьте: Add to PATH, pip, tcl/tk.")
    return 1


if __name__ == "__main__":
    sys.exit(main())