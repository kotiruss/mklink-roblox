"""Предупреждение о том, что Roblox уже установлен."""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import Container, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Button, Label, RichLog
from rich.markup import escape


class WarningInstalledScreen(ModalScreen):
    def __init__(self, findings):
        super().__init__()
        self.findings = findings

    def compose(self) -> ComposeResult:
        with Container(id="warning-dialog"):
            yield Label(
                "⚠  Roblox уже установлен на этом компьютере!\n"
                "Установка поверх может привести к конфликту файлов\n"
                "и сломанным mklink-связям.\n"
                "Рекомендуется сначала выполнить \\[U] — полное удаление.",
                id="warning-label",
            )
            yield RichLog(id="findings-log", max_lines=200, markup=True)
            with Horizontal(id="dialog-buttons"):
                yield Button("Всё равно установить", id="yes", variant="warning")
                yield Button("Отмена (сначала удалить)", id="no", variant="success")

    def on_mount(self):
        log = self.query_one("#findings-log", RichLog)
        log.write("[bold yellow]Найденные следы Roblox:[/bold yellow]")
        for i, (cat, desc) in enumerate(self.findings, 1):
            log.write(f"  {i}. [cyan]{escape(cat)}[/cyan]: {escape(desc)}")
        self.query_one("#no", Button).focus()

    @on(Button.Pressed)
    def _press(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")
