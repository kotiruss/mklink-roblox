"""Общие помощники главного экрана: статус, лог, блокировка меню."""
from __future__ import annotations

from pathlib import Path

from textual.widgets import ListView, RichLog, Static


class AppHelperMixin:
    def _has_installer(self) -> bool:
        try:
            d = self.settings.get("installer_dir") or ""
            if not d:
                return False
            p = Path(d)
            if not p.exists():
                return False
            for exe in p.glob("*.exe"):
                n = exe.name.lower()
                if ("roblox" in n and "launcher" not in n
                        and exe.stat().st_size > 0):
                    return True
        except Exception:
            pass
        return False

    def _update_status(self, text: str, style: str = ""):
        try:
            st = self.query_one("#status", Static)
            st.update(text if not style else f"[{style}]{text}[/{style}]")
        except Exception:
            pass

    def _log(self, msg: str):
        try:
            self.query_one("#live-log", RichLog).write(msg)
        except Exception:
            pass

    def _set_busy(self, v: bool):
        self.busy = v
        try:
            self.query_one("#menu", ListView).disabled = v
        except Exception:
            pass
