"""Полное удаление Roblox: мост к экрану проверки и фоновый воркер."""
from __future__ import annotations

import inspect
import threading

from textual import work

from ..dialogs import ConfirmScreen
from ..review import UninstallReviewScreen


class UninstallActions:
    def action_uninstall(self):
        if self.busy:
            self._update_status("Операция уже выполняется, подождите...", "yellow")
            return

        def _after(ok: bool):
            if ok:
                self._run_uninstall_worker()

        self.push_screen(
            ConfirmScreen(
                "Полное удаление Roblox.\n\n"
                "1) Сначала программа просканирует все локальные диски, реестр "
                "и профили пользователей — это только чтение.\n"
                "2) Затем покажет список найденного с флажками: отмечайте кликом, "
                "Space или Enter; A / N / I / D — массовые действия.\n\n"
                "Сомнительные пути по умолчанию НЕ отмечены.\n"
                "Системные папки, ваши скриншоты/записи (кроме папки клипов "
                "Videos\\Roblox), бэкапы, данные браузера и сам RobloxFix "
                "удалению не подлежат.\n\n"
                "Продолжить?",
                default_no=True,
            ),
            callback=_after,
        )

    def _review_uninstall_blocking(self, decisions):
        """
        Мост «рабочий поток → модальный экран».
        Возвращает list[Path] или None (отмена).
        """
        coverage = []
        try:
            from ...core.uninstall_cleanup import last_coverage
            coverage = last_coverage()
        except Exception:
            pass

        done = threading.Event()
        box = {}

        def _cb(res):
            box["res"] = res
            done.set()

        try:
            self.call_from_thread(
                self.push_screen,
                UninstallReviewScreen(decisions, coverage),
                _cb,
            )
        except Exception:
            self.logger.exception("Не удалось открыть экран проверки удаления")
            self._uninstall_cancelled = True
            return None

        self.call_from_thread(
            self._update_status,
            "⏸ Проверьте список: клик или Space/Enter — отметить строку.",
            "yellow")

        while not done.wait(0.25):
            if not getattr(self, "is_running", True):
                self._uninstall_cancelled = True
                return None

        res = box.get("res")
        if not res:                     # None или пустой список = отмена
            self._uninstall_cancelled = True
        return res

    @work(thread=True, exclusive=True)
    def _run_uninstall_worker(self):
        self._uninstall_cancelled = False
        self.call_from_thread(self._set_busy, True)
        self.call_from_thread(
            self._update_status,
            "⏳ Поиск следов Roblox на всех дисках (только чтение)...", "yellow")
        try:
            # Подпись проверяем заранее, а не через except TypeError:
            # иначе ошибка ВНУТРИ функции привела бы к повторному удалению.
            supports_review = False
            try:
                supports_review = "review_fn" in inspect.signature(
                    self.run_uninstall_fn).parameters
            except (TypeError, ValueError):
                supports_review = False

            if supports_review:
                ok = self.run_uninstall_fn(
                    self.logger, review_fn=self._review_uninstall_blocking)
            else:
                self.logger.warning(
                    "run_uninstall_fn не поддерживает review_fn — "
                    "удаляю только уверенно опознанное (AUTO). Обновите main.py.")
                self.call_from_thread(
                    self._update_status, "⏳ Полное удаление Roblox...", "yellow")
                ok = self.run_uninstall_fn(self.logger)

            if self._uninstall_cancelled:
                self.call_from_thread(
                    self._update_status,
                    "Удаление отменено на этапе проверки — ничего не удалено.",
                    "yellow")
            elif ok:
                self.call_from_thread(self._update_status,
                                      "✓ Удаление завершено", "green")
            else:
                self.call_from_thread(self._update_status,
                                      "✗ Ошибка удаления (см. лог)", "red")
        except Exception as e:
            self.logger.exception("uninstall worker error")
            self.call_from_thread(self._update_status, f"✗ Ошибка: {e}", "red")
        finally:
            self.call_from_thread(self._set_busy, False)
