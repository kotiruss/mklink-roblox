import os
import tempfile
import shutil
import subprocess
from pathlib import Path

from ..config import get_mappings
from ..settings import DEFAULT_TARGET_ROOT, load_settings


def _target_drive_letter() -> str:
    """Буква диска целевой папки из настроек (без зашитой буквы)."""
    try:
        root = load_settings().get("target_root") or DEFAULT_TARGET_ROOT
        drive = Path(str(root)).drive
        if drive:
            return drive[0].upper()
    except Exception:
        pass
    sd = os.environ.get("SystemDrive") or (Path(__file__).resolve().drive or "C:")
    return str(sd).rstrip(":\\/")[:1].upper() or "C"


def is_reparse_point(path):
    try:
        result = subprocess.run(f'fsutil reparsepoint query "{path}"',
                                shell=True, capture_output=True, text=True)
        return result.returncode == 0
    except Exception:
        return False


def get_free_space_gb(drive_letter):
    try:
        usage = shutil.disk_usage(drive_letter + ":\\")
        return usage.free / (1024 ** 3)
    except Exception:
        return 0.0


class PreFlightChecks:
    def __init__(self, logger):
        self.logger = logger

    def check_script_files(self, script_dir, skip_nuke):
        self.logger.info("[STEP 1] CHECK SCRIPT FILES")
        self.logger.info("-" * 60)
        missing = []
        if not (script_dir / "main.py").exists():
            missing.append("main.py")
        if not skip_nuke and not (script_dir / "RobloxFix.bat").exists():
            missing.append("RobloxFix.bat")
        if missing:
            self.logger.error(f"Missing: {', '.join(missing)}")
            return False
        self.logger.info("[OK] All script files present.")
        return True

    def check_drives(self):
        self.logger.info("[STEP 2] CHECK DRIVES")
        self.logger.info("-" * 60)
        try:
            letter = _target_drive_letter()
            drive_path = f"{letter}:\\"
            if not letter or not os.path.exists(drive_path):
                self.logger.error(f"Drive {letter}: does not exist.")
                return False
            # Тот же диск, что и системный, допустим (однодисковые машины).
            self.logger.info(f"Target drive: {letter}:")
            self.logger.info("[OK] Drives check passed.")
            return True
        except Exception as e:
            self.logger.error(f"Error: {e}")
            return False

    def check_source_dirs(self):
        self.logger.info("[STEP 3] CHECK SOURCE FOLDERS")
        self.logger.info("-" * 60)
        ok = True
        for src, _ in get_mappings():
            if not src.exists():
                self.logger.error(f"{src} - DOES NOT EXIST!")
                ok = False
            else:
                self.logger.info(f"{src} - exists")
        self.logger.info("[OK] All source folders found." if ok
                         else "One or more source folders missing.")
        return ok

    def check_target_dirs(self):
        """
        После полного удаления корня целей его нет — это нормально.
        Создаём недостающих родителей, а не падаем с ошибкой.
        Пустая существующая цель — тоже не ошибка: она будет заполнена
        копированием на этапе mklink.
        """
        self.logger.info("[STEP 4] CHECK TARGET FOLDERS")
        self.logger.info("-" * 60)
        ok = True
        for _, target in get_mappings():
            if not target.exists():
                self.logger.warning(f"{target} not exist. Will be created later.")
                parent = target.parent
                if not parent.exists():
                    try:
                        parent.mkdir(parents=True, exist_ok=True)
                        self.logger.info(f"Created parent folder: {parent}")
                    except OSError as e:
                        self.logger.error(f"Cannot create {parent}: {e}")
                        ok = False
                        continue
                try:
                    test = parent / ".roblox_test"
                    test.mkdir(exist_ok=True)
                    test.rmdir()
                    self.logger.info(f"Write access to {parent} OK")
                except OSError:
                    self.logger.error(f"No write permission to {parent}")
                    ok = False
            else:
                try:
                    if not any(target.iterdir()):
                        self.logger.warning(
                            f"{target} — пустая папка (будет заполнена копированием)")
                    else:
                        self.logger.info(f"{target} - exists, contains data")
                except PermissionError:
                    self.logger.error(f"Cannot access {target}")
                    ok = False
        self.logger.info("[OK] All target folders ready." if ok
                         else "Problems with target folders.")
        return ok

    def check_free_space(self):
        self.logger.info("[STEP 5] CHECK FREE SPACE")
        self.logger.info("-" * 60)
        total = 0
        need = False
        for src, _ in get_mappings():
            if not src.exists() or is_reparse_point(src):
                continue
            need = True
            try:
                total += sum(f.stat().st_size for f in src.rglob("*") if f.is_file())
            except Exception:
                pass
        if not need:
            self.logger.info("[OK] No copy needed (all symlinks).")
            return True
        free = get_free_space_gb(_target_drive_letter())
        needed = total / (1024 ** 3)
        self.logger.info(f"Required ~{needed:.2f} GB, available {free:.2f} GB")
        if free < needed + 1:
            self.logger.error(f"Not enough space (need {needed + 1:.2f} GB)")
            return False
        self.logger.info("[OK] Space check passed.")
        return True

    def check_symlink_privileges(self):
        self.logger.info("[STEP 6] CHECK SYMLINK PRIVILEGES")
        self.logger.info("-" * 60)
        test_dir = Path(tempfile.gettempdir()) / "roblox_symlink_test"
        test_target = Path(tempfile.gettempdir()) / "roblox_target_test"
        try:
            test_target.mkdir(exist_ok=True)
            if test_dir.exists() or os.path.islink(str(test_dir)):
                try:
                    os.rmdir(str(test_dir))
                except OSError:
                    pass
            r = subprocess.run(f'mklink /D "{test_dir}" "{test_target}"',
                               shell=True, capture_output=True, text=True)
            if r.returncode != 0:
                self.logger.error(f"Failed to create test symlink: {r.stderr}")
                return False
            if not test_dir.exists():
                self.logger.error("Test symlink not created.")
                return False
            os.rmdir(str(test_dir))
            test_target.rmdir()
            self.logger.info("[OK] Test symlink created successfully.")
            return True
        except Exception as e:
            self.logger.error(f"Error: {e}")
            return False

    def check_installer(self, installer_path):
        self.logger.info("[STEP 7] CHECK INSTALLER")
        self.logger.info("-" * 60)
        if installer_path is None:
            self.logger.warning("Installer not found. Reinstall unavailable.")
            return True
        self.logger.info(f"Found: {installer_path}")
        self.logger.info("[OK] Installer available.")
        return True