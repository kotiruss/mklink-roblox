"""Установка Roblox: скачивание установщика, проверки, запуск воркера."""
from __future__ import annotations

from textual import work

from ... import settings as S
from ...services.installer_manager import InstallerManager
from ..dialogs import ConfirmScreen, WarningInstalledScreen

try:
    from ...core.install_detect import detect_installed_roblox
    HAS_INSTALL_DETECT = True
except ImportError:
    HAS_INSTALL_DETECT = False

    def detect_installed_roblox():
        return []


class InstallActions:
    def action_install(self):
        if self.busy:
            self._update_status("Операция уже выполняется, подождите...", "yellow")
            return
        if self._downloading:
            self._update_status(
                "⏳ Установщик ещё скачивается. Подождите и нажмите I снова.",
                "yellow",
            )
            return
        if not self._has_installer():
            self._download_for_install()
            return
        self._install_check_installed()

    @work(thread=True, exclusive=True)
    def _download_for_install(self):
        self.call_from_thread(self._set_busy, True)
        self.call_from_thread(
            self._update_status, "⏳ Скачивание установщика...", "yellow")
        path = None
        try:
            settings = S.load_settings()
            mgr = InstallerManager(self.logger, settings.get("installer_dir"))
            path = mgr.ensure_latest()
        except Exception:
            self.logger.exception("download for install error")
        self.call_from_thread(self._set_busy, False)
        if path is None:
            self.call_from_thread(
                self._update_status,
                "✗ Не удалось скачать установщик. Проверьте сеть.", "red")
            return
        self.call_from_thread(
            self._update_status, f"✓ Установщик: {path.name}", "green")
        self.call_from_thread(self._install_check_installed)

    def _install_check_installed(self):
        """Вызывается на главном потоке: проверяем, установлен ли Roblox."""
        findings = detect_installed_roblox() if HAS_INSTALL_DETECT else []
        if findings:
            self.push_screen(
                WarningInstalledScreen(findings),
                callback=self._install_after_warning,
            )
        else:
            self._install_after_warning(True)

    def _install_after_warning(self, proceed: bool):
        if not proceed:
            self._update_status(
                "Установка отменена (Roblox уже установлен). "
                "Сначала удалите через \\[U].", "yellow",
            )
            return

        def _after(ok: bool):
            if ok:
                self._run_install_worker()

        self.push_screen(
            ConfirmScreen("Запустить установку Roblox?", default_no=False),
            callback=_after,
        )

    @work(thread=True, exclusive=True)
    def _run_install_worker(self):
        self.call_from_thread(self._set_busy, True)
        self.call_from_thread(
            self._update_status, "⏳ Установка Roblox...", "yellow")
        try:
            ok = self.run_install_fn(self.logger)   # без скачивания
            if ok:
                self.call_from_thread(self._update_status,
                                      "✓ Установка завершена", "green")
            else:
                self.call_from_thread(self._update_status,
                                      "✗ Ошибка установки (см. лог)", "red")
        except Exception as e:
            self.logger.exception("install worker error")
            self.call_from_thread(self._update_status, f"✗ Ошибка: {e}", "red")
        finally:
            self.call_from_thread(self._set_busy, False)
