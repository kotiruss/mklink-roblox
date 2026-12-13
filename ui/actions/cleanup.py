"""Действия очистки кеша и очистки с mklink."""
from __future__ import annotations

from textual import work

from ..dialogs import ConfirmScreen


class CleanupActions:
    def action_cleanup(self):
        self._start_cleanup(do_mklink=False)

    def action_cleanup_mklink(self):
        self._start_cleanup(do_mklink=True)

    def _start_cleanup(self, do_mklink: bool):
        if self.busy:
            self._update_status("Операция уже выполняется, подождите...", "yellow")
            return
        q = ("Выполнить очистку + mklink (перенос на выбранный диск)?"
             if do_mklink else
             "Выполнить только очистку (без mklink)?")

        def _after(ok: bool):
            if ok:
                self._run_cleanup_worker(do_mklink)

        self.push_screen(ConfirmScreen(q, default_no=False), callback=_after)

    @work(thread=True, exclusive=True)
    def _run_cleanup_worker(self, do_mklink: bool):
        self.call_from_thread(self._set_busy, True)
        mode = "ОЧИСТКА + MKLINK" if do_mklink else "ТОЛЬКО ОЧИСТКА"
        self.call_from_thread(self._update_status, f"⏳ {mode}...", "yellow")
        try:
            ok = self.run_fix_fn(
                self.logger,
                do_mklink=do_mklink,
                skip_nuke=False,
                ask_func=lambda q: True,
                auto_retry=False,
            )
            if ok:
                self.call_from_thread(self._update_status,
                                      f"✓ {mode} завершено успешно", "green")
            else:
                self.call_from_thread(self._update_status,
                                      f"✗ {mode} завершилось с ошибкой (см. лог)",
                                      "red")
        except Exception as e:
            self.logger.exception("cleanup worker error")
            self.call_from_thread(self._update_status, f"✗ Ошибка: {e}", "red")
        finally:
            self.call_from_thread(self._set_busy, False)
