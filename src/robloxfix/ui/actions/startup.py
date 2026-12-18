"""Фоновое скачивание установщика при старте TUI."""
from __future__ import annotations

from rich.markup import escape
from textual import work

from ... import settings as S
from ...services.installer_manager import InstallerManager


class StartupActions:
    @work(thread=True, exclusive=False)
    def _start_startup_download(self):
        """
        Скачивает последний RobloxPlayerInstaller.exe в install_roblox.
        Выполняется в фоне при старте TUI. НЕ устанавливает.
        """
        self._downloading = True
        self.call_from_thread(
            self._update_status,
            "⏳ Скачивание последнего установщика Roblox...", "yellow",
        )
        path = None
        fallback = False
        try:
            settings = S.load_settings()
            mgr = InstallerManager(self.logger, settings.get("installer_dir"))
            path = mgr.ensure_latest()
            fallback = mgr.downloader.used_fallback
        except Exception:
            self.logger.exception("startup download error")
            path = None
        self._downloading = False

        if path is None:
            self.call_from_thread(
                self._update_status,
                "⚠ Не удалось скачать установщик. Остальные функции работают, "
                "при \\[I] попробуем снова.",
                "yellow",
            )
            self.call_from_thread(
                self._log,
                "[yellow]Startup download failed. Installer not available.[/yellow]",
            )
        elif fallback:
            self.call_from_thread(
                self._update_status,
                f"⚠ Скачать новую версию не удалось — используем прежний "
                f"установщик: {path.name}.",
                "yellow",
            )
            self.call_from_thread(
                self._log,
                f"[yellow]Download failed, using previous installer: "
                f"{escape(str(path))}[/yellow]",
            )
        else:
            size_mb = path.stat().st_size / (1024 * 1024)
            self.call_from_thread(
                self._update_status,
                f"✓ Установщик готов: {path.name} ({size_mb:.1f} MB). "
                "Выберите действие ↑/↓ + Enter.",
                "green",
            )
            self.call_from_thread(
                self._log,
                f"[green]Installer ready: {escape(str(path))} "
                f"({size_mb:.1f} MB)[/green]",
            )
