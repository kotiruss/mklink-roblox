from __future__ import annotations

import http.client
import os
import shutil
import urllib.request
import urllib.error
from pathlib import Path

# Та же ссылка, что у кнопки «Download» на https://www.roblox.com/download.
# Адрес стабильный: сервер делает редирект на актуальный
#   https://setup.rbxcdn.com/version-<hash>-RobloxPlayerInstaller.exe
# При выходе новой версии меняется только цель редиректа, не эта ссылка.
ROBLOX_INSTALLER_URL = ("https://www.roblox.com/download/client"
                        "?os=win&renderingPlatform=nextjs")
ROBLOX_LAUNCHER_URL = ROBLOX_INSTALLER_URL   # обратная совместимость

INSTALLER_NAME = "RobloxPlayerInstaller.exe"

# Старый «лаунчер» (setup.rbxcdn.com/RobloxPlayerLauncher.exe) ломается:
# он тянет файлы с s3.amazonaws.com и получает Forbidden. Его не используем.
LEGACY_NAMES = ("RobloxPlayerLauncher.exe",)

MIN_INSTALLER_BYTES = 1_000_000          # настоящий ~13 МБ; всё меньше — мусор/ошибка
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")


class InstallerDownloader:
    def __init__(self, logger, installer_dir: Path):
        self.logger = logger
        self.installer_dir = Path(installer_dir)
        self.used_fallback = False

    def _clean_dir(self):
        """Удаляет все .exe из папки установщика (защита от двух установщиков)."""
        if not self.installer_dir.exists():
            return
        for exe in self.installer_dir.glob("*.exe"):
            try:
                exe.unlink()
                self.logger.info(f"Removed old installer: {exe.name}")
            except OSError as e:
                self.logger.warning(f"Could not remove {exe}: {e}")

    def _remove_legacy(self):
        """Удаляет заведомо нерабочий старый RobloxPlayerLauncher.exe."""
        for name in LEGACY_NAMES:
            p = self.installer_dir / name
            try:
                if p.exists():
                    p.unlink()
                    self.logger.info(f"Removed legacy launcher: {name}")
            except OSError as e:
                self.logger.warning(f"Could not remove legacy {name}: {e}")

    @staticmethod
    def _looks_like_exe(path: Path) -> bool:
        try:
            if path.stat().st_size < MIN_INSTALLER_BYTES:
                return False
            with open(path, "rb") as f:
                return f.read(2) == b"MZ"
        except OSError:
            return False

    def download_latest(self) -> Path | None:
        """
        Скачивает актуальный RobloxPlayerInstaller.exe по ссылке с roblox.com/download
        (редирект на setup.rbxcdn.com/version-<hash>-RobloxPlayerInstaller.exe).

        Старые .exe удаляются ТОЛЬКО после успешного скачивания и проверки
        (размер + сигнатура MZ). Если скачать не удалось, но от прошлого раза
        остался нормальный установщик — возвращает его (self.used_fallback = True).
        Если ничего нет — возвращает None.
        """
        self.used_fallback = False
        try:
            self.installer_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self.logger.error(f"Cannot create installer dir {self.installer_dir}: {e}")
            return None

        self._remove_legacy()

        target = self.installer_dir / INSTALLER_NAME
        tmp = target.with_suffix(".exe.part")

        self.logger.info(f"Downloading latest Roblox installer from {ROBLOX_INSTALLER_URL} ...")
        try:
            req = urllib.request.Request(
                ROBLOX_INSTALLER_URL, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                self.logger.info(f"Resolved to: {resp.geturl()}")
                expected = resp.headers.get("Content-Length")
                with open(tmp, "wb") as f:
                    shutil.copyfileobj(resp, f)

            got = tmp.stat().st_size
            if expected and expected.isdigit() and int(expected) != got:
                raise OSError(f"incomplete download ({got} of {expected} bytes)")
            if not self._looks_like_exe(tmp):
                raise OSError(f"downloaded file is not a valid installer ({got} bytes)")

            # скачано и проверено — теперь чистим старые .exe и ставим новый
            self._clean_dir()
            tmp.replace(target)

            size_mb = target.stat().st_size / (1024 * 1024)
            self.logger.info(f"[OK] Downloaded {target.name} ({size_mb:.1f} MB)")
            return target
        except (urllib.error.URLError, http.client.HTTPException,
                OSError, TimeoutError, ValueError) as e:
            self.logger.error(f"Download failed: {e}")
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            # прежний нормальный установщик (если есть) — используем его
            if self._looks_like_exe(target):
                self.used_fallback = True
                self.logger.warning(
                    f"Using previously downloaded installer: {target.name}")
                return target
            return None
