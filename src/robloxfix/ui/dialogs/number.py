"""Ввод одного целого числа (таймауты и т.п.)."""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import Container, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label


class NumberInputScreen(ModalScreen):
    def __init__(self, title: str, current: int):
        super().__init__()
        self.title_text = title
        self.current = current

    def compose(self) -> ComposeResult:
        with Container(id="dialog"):
            yield Label(self.title_text, id="dialog-label")
            yield Input(value=str(self.current), id="num-input", type="integer")
            with Horizontal(id="dialog-buttons"):
                yield Button("OK", id="ok", variant="success")
                yield Button("Отмена", id="cancel")

    def on_mount(self):
        inp = self.query_one("#num-input", Input)
        inp.focus()
        inp.cursor_position = len(inp.value)

    @on(Button.Pressed)
    def _press(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            self._submit()
        else:
            self.dismiss(None)

    @on(Input.Submitted)
    def _on_submit(self, _event) -> None:
        self._submit()

    def _submit(self):
        try:
            v = int(self.query_one("#num-input", Input).value)
            self.dismiss(v)
        except ValueError:
            self.dismiss(None)
