"""Экран настроек приложения."""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, ListItem, ListView, Static

from ... import config
from ... import settings as S
from ..dialogs import ConfirmScreen
from .settings_handlers import HANDLERS
from .settings_model import build_items


class SettingsScreen(Screen):
    BINDINGS = [Binding("escape", "back", "Назад")]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("НАСТРОЙКИ  (Enter / клик — изменить)", id="settings-title")
        yield ListView(id="settings-list")
        with Horizontal(id="settings-actions"):
            yield Button("Сбросить к умолчаниям", id="reset", variant="warning")
            yield Button("Назад", id="back", variant="primary")
        yield Footer()

    def on_mount(self):
        self.refresh_list()

    def refresh_list(self):
        s = S.load_settings()
        lv = self.query_one("#settings-list", ListView)
        items = build_items(s)
        # Не пересоздаём элементы: ListView.clear() асинхронный, и повторное
        # добавление с теми же id даёт DuplicateIds. Обновляем текст на месте.
        existing = {c.id: c for c in lv.children}
        if existing:
            for item in items:
                widget = existing.get(item.id)
                if widget is not None:
                    widget.query_one(Static).update(item.text)
            return
        for item in items:
            is_header = item.kind == "header"
            lv.append(
                ListItem(
                    Static(item.text),
                    id=item.id,
                    classes="settings-category-header" if is_header else None,
                    disabled=is_header,
                )
            )

    @on(ListView.Selected)
    def _on_select(self, event: ListView.Selected) -> None:
        handler = HANDLERS.get(event.item.id)
        if handler is not None:
            handler(self, S.load_settings())

    @on(Button.Pressed, "#back")
    def _back_btn(self) -> None:
        self.action_back()

    @on(Button.Pressed, "#reset")
    def _reset_btn(self) -> None:
        def _after(ok):
            if ok:
                S.save_settings(S.DEFAULT_SETTINGS.copy())
                config.clear_client_cache()
                config.clear_data_cache()
                self.refresh_list()

        self.app.push_screen(
            ConfirmScreen("Сбросить ВСЕ настройки к умолчаниям?", default_no=True),
            callback=_after,
        )

    def action_back(self):
        self.app.pop_screen()
