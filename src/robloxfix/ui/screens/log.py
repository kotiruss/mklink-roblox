"""Экран просмотра последнего лог-файла."""
from __future__ import annotations

from rich.markup import escape
from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, RichLog

from ... import config


class LogScreen(Screen):
    BINDINGS = [Binding("escape", "back", "Назад")]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield RichLog(id="log-view", max_lines=5000, markup=True)
        with Horizontal(id="settings-actions"):
            yield Button("Назад", id="back", variant="primary")
        yield Footer()

    def on_mount(self):
        log = self.query_one("#log-view", RichLog)
        logs = sorted(config.LOGS_DIR.glob("*.log"),
                      key=lambda p: p.stat().st_mtime, reverse=True)
        if not logs:
            log.write("[yellow]Логи не найдены[/yellow]")
            return
        log.write(f"[bold]Файл:[/bold] {escape(str(logs[0]))}")
        log.write("─" * 60)
        try:
            content = logs[0].read_text(encoding="utf-8", errors="ignore")
            for line in content.splitlines():
                log.write(Text.from_ansi(line))
        except Exception as e:
            log.write(f"[red]Ошибка чтения: {escape(str(e))}[/red]")

    @on(Button.Pressed, "#back")
    def _back_btn(self) -> None:
        self.action_back()

    def action_back(self):
        self.app.pop_screen()
