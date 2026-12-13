"""Модальное подтверждение «Да / Нет»."""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import Container, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Button, Label


class ConfirmScreen(ModalScreen):
    def __init__(self, question: str, default_no: bool = False):
        super().__init__()
        self.question = question
        self.default_no = default_no

    def compose(self) -> ComposeResult:
        with Container(id="dialog"):
            yield Label(self.question, id="dialog-label")
            with Horizontal(id="dialog-buttons"):
                yield Button("Да", id="yes",
                             variant="error" if self.default_no else "success")
                yield Button("Нет", id="no",
                             variant="success" if self.default_no else "error")

    def on_mount(self):
        btn_id = "#no" if self.default_no else "#yes"
        self.query_one(btn_id, Button).focus()

    @on(Button.Pressed)
    def _press(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")
