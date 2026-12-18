"""Экран проверки перед удалением.

AUTO  — отмечен, ASK — не отмечен, NEVER — заблокирован.
Возвращает list[Path] или None (отмена).
"""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Button, Label, RichLog, SelectionList, Static

from .details import build_summary, write_details
from .list import ReviewList

HINT = (
    "ЛКМ / Space / Enter — отметить или снять  ·  ↑/↓, Home/End, PgUp/PgDn — "
    "перемещение\n"
    "A — все  ·  N — снять  ·  I — инверсия  ·  D — только авто  ·  Esc — отмена"
)


class UninstallReviewScreen(ModalScreen):
    BINDINGS = [
        Binding("escape", "cancel", "Отмена"),
        Binding("a", "select_all", "Все", show=False),
        Binding("n", "clear_all", "Снять", show=False),
        Binding("i", "invert", "Инверсия", show=False),
        Binding("d", "defaults", "Только авто", show=False),
    ]

    def __init__(self, decisions, coverage=None):
        super().__init__()
        self.decisions = list(decisions)
        self.coverage = list(coverage or [])

    def compose(self) -> ComposeResult:
        with Container(id="review-dialog"):
            yield Label("Проверка перед удалением", id="review-title")
            yield Static("", id="review-summary")
            yield Static(HINT, id="review-hint")
            with Horizontal(id="review-tools"):
                yield Button("Отметить все", id="all", variant="primary")
                yield Button("Снять все", id="none")
                yield Button("Инвертировать", id="invert")
                yield Button("Только авто", id="defaults", variant="success")
            yield ReviewList(self.decisions, id="review-list")
            yield RichLog(id="review-why", max_lines=200, markup=True)
            with Horizontal(id="dialog-buttons"):
                yield Button("Удалить отмеченное", id="yes", variant="error")
                yield Button("Отмена", id="no", variant="success")

    def on_mount(self):
        self._refresh_summary()
        self.call_after_refresh(self._focus_list)

    def _focus_list(self):
        rl = self.query_one("#review-list", ReviewList)
        rl.focus()
        if self.decisions:
            first = next((i for i, d in enumerate(self.decisions)
                          if d.verdict != "never"), 0)
            rl.highlighted = first
            self._show_details(first)
        else:
            self.query_one("#review-why", RichLog).write(
                "[green]Следов Roblox не найдено — удалять нечего.[/green]")

    # ---------- события списка ----------
    @on(SelectionList.SelectedChanged)
    def _on_selected_changed(self, event: SelectionList.SelectedChanged) -> None:
        self._refresh_summary()

    @on(SelectionList.SelectionHighlighted)
    def _on_selection_highlighted(
            self, event: SelectionList.SelectionHighlighted) -> None:
        self._show_details(event.selection_index)

    # ---------- панели ----------
    def _refresh_summary(self):
        try:
            rl = self.query_one("#review-list", ReviewList)
            widget = self.query_one("#review-summary", Static)
        except Exception:
            return
        widget.update(build_summary(len(self.decisions), rl.counts(),
                                    self.coverage))

    def _show_details(self, i: int):
        try:
            log = self.query_one("#review-why", RichLog)
        except Exception:
            return
        log.clear()
        if not (0 <= i < len(self.decisions)):
            return
        write_details(log, self.decisions[i])

    # ---------- действия ----------
    def _list(self) -> ReviewList:
        return self.query_one("#review-list", ReviewList)

    def action_select_all(self):
        rl = self._list()
        rl.select_all()
        rl.focus()

    def action_clear_all(self):
        rl = self._list()
        rl.deselect_all()
        rl.focus()

    def action_invert(self):
        rl = self._list()
        rl.invert()
        rl.focus()

    def action_defaults(self):
        rl = self._list()
        rl.reset_default()
        rl.focus()

    def action_cancel(self):
        self.dismiss(None)

    @on(Button.Pressed)
    def _press(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "no":
            self.dismiss(None)
        elif bid == "yes":
            self.dismiss(self._list().selected_paths)
        elif bid in ("all", "none", "invert", "defaults"):
            rl = self._list()
            {"all": rl.select_all, "none": rl.deselect_all,
             "invert": rl.invert, "defaults": rl.reset_default}[bid]()
            rl.focus()
