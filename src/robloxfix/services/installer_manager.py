from __future__ import annotations

import subprocess
import time
from pathlib import Path
from .downloader import InstallerDownloader


class InstallerManager:
    def __init__(self, logger, installer_dir=None):
        self.logger = logger
        self.installer_dir = Path(installer_dir) if installer_dir else Path("install_roblox")
        self.downloader = InstallerDownloader(logger, self.installer_dir)
        self.installer_path = self._find_installer()

    def _find_installer(self):
        if not self.installer_dir.exists():
            return None
        for exe in self.installer_dir.glob("*.exe"):
            n = exe.name.lower()
            if "roblox" in n and "launcher" not in n:
                return exe
        return None

    def ensure_latest(self) -> Path | None:
        """Скачивает последний установщик (удаляя старые .exe)."""
        path = self.downloader.download_latest()
        self.installer_path = path
        return path

    def run_only(self) -> bool:
        """
        Запускает УЖЕ скачанный установщик, ничего не перекачивает.
        Требует, чтобы файл существовал (обычно создаётся ensure_latest()
        при старте программы).
        """
        if not self.installer_path or not self.installer_path.exists():
            self.logger.error("No installer available. Call ensure_latest() first.")
            return False

        self.logger.info(f"Running installer: {self.installer_path}")
        try:
            result = subprocess.run(
                [str(self.installer_path)], shell=True, timeout=600,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if result.returncode == 0:
                self.logger.info("[OK] Installer finished successfully.")
                return True
            self.logger.warning(f"Installer finished with code {result.returncode}.")
            return result.returncode == 0
        except subprocess.TimeoutExpired:
            self.logger.error("Installer timeout (10 min).")
            return False
        except Exception as e:
            self.logger.error(f"Error running installer: {e}")
            return False

    def run_and_retry(self, mappings, file_ops, symlink_mgr, ask_func):
        """Скачать свежий (для retry после ошибки) + запустить + повторить mklink."""
        if not self.ensure_latest():
            self.logger.error("Could not obtain Roblox installer.")
            return False

        self.logger.info(f"Found installer: {self.installer_path}")
        self.logger.info("Running Roblox installer...")
        try:
            result = subprocess.run(
                str(self.installer_path), shell=True, timeout=300,
                capture_output=True, text=True, encoding="utf-8", errors="ignore",
            )
            if result.returncode == 0:
                self.logger.info("[OK] Installation completed successfully.")
            else:
                self.logger.warning(
                    f"Installer finished with code {result.returncode}, continuing...")
            time.sleep(5)
        except subprocess.TimeoutExpired:
            self.logger.error("Installation timeout (5 min).")
        except Exception as e:
            self.logger.error(f"Error running installer: {e}")
            return False

        self.logger.info("Retrying symlink creation...")
        ok = True
        for src, target in mappings:
            if not symlink_mgr.process_mapping(src, target, file_ops, ask_func):
                ok = False
                self.logger.error(f"Retry failed for {src} -> {target}")
        return ok