"""Список с флажками на базе SelectionList.

Textual сам рисует чекбоксы, обрабатывает клики, Space/Enter, стрелки,
Home/End, PageUp/PageDown и подсветку строки.  Здесь добавляем: пропуск
«ЗАПРЕТ» при массовых действиях, заметный фон отмеченных строк и показ
причины запрета по клику.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, List

from rich.segment import Segment
from rich.style import Style
from textual.strip import Strip
from textual.widgets import SelectionList
from textual.widgets.selection_list import Selection

from ..theme import COL_MUTED, COL_SELECTED_BG, COL_SELECTED_BG_CURSOR
from .prompt import review_prompt


class ReviewList(SelectionList[int]):
    def __init__(self, decisions, **kwargs) -> None:
        self.decisions = list(decisions)
        selections = [
            Selection(
                review_prompt(d),
                i,
                initial_state=(bool(getattr(d, "default_delete", False))
                               and d.verdict != "never"),
                disabled=(d.verdict == "never"),
            )
            for i, d in enumerate(self.decisions)
        ]
        super().__init__(*selections, **kwargs)

    # ---------- публичное API ----------
    @property
    def selected_paths(self) -> List[Path]:
        return [self.decisions[i].path for i in sorted(self.selected)]

    def counts(self):
        n_auto = sum(1 for d in self.decisions if d.verdict == "auto")
        n_ask = sum(1 for d in self.decisions if d.verdict == "ask")
        n_never = sum(1 for d in self.decisions if d.verdict == "never")
        return n_auto, n_ask, n_never, len(self.selected)

    def _apply_enabled(self, change: Callable[[int], bool]) -> None:
        """Массовое действие только по строкам, доступным для выбора."""
        def apply(value: int) -> bool:
            if self.decisions[value].verdict == "never":
                return False
            return change(value)
        self._apply_to_all(apply)

    def select_all(self) -> None:
        self._apply_enabled(self._select)

    def deselect_all(self) -> None:
        self._apply_enabled(self._deselect)

    def invert(self) -> None:
        def change(value: int) -> bool:
            if value in self._selected:
                return self._deselect(value)
            return self._select(value)
        self._apply_enabled(change)

    def reset_default(self) -> None:
        def change(value: int) -> bool:
            want = bool(getattr(self.decisions[value], "default_delete", False))
            target = self._select if want else self._deselect
            return target(value)
        self._apply_enabled(change)

    # ---------- отрисовка ----------
    def render_line(self, y: int) -> Strip:
        """Понятный чекбокс и фон всей строки для отмеченных элементов."""
        strip = super().render_line(y)
        _, scroll_y = self.scroll_offset
        index = scroll_y + y
        if 0 <= index < len(self.decisions):
            d = self.decisions[index]
            selected = index in self._selected
            locked = d.verdict == "never"
            glyph = "×" if locked else ("☑" if selected else "☐")
            color = "red" if locked else ("green" if selected else COL_MUTED)
            segments = list(strip)
            if len(segments) >= 2:        # [▐][X][▌][ ][текст...]
                inner = segments[1]
                segments[1] = Segment(
                    glyph, Style(color=color, bold=True), inner.control)
                strip = Strip(segments, strip.cell_length)
        if index not in self._selected:
            return strip
        bg = (COL_SELECTED_BG_CURSOR if index == self.highlighted
              else COL_SELECTED_BG)
        style = Style(bgcolor=bg)
        strip = Strip(Segment.apply_style(strip, post_style=style),
                      strip.cell_length)
        return strip.extend_cell_length(
            self.scrollable_content_region.width, style)

    # ---------- мышь ----------
    async def _on_click(self, event) -> None:
        # Обрабатываем клик сами: Textual вызывает обработчики всех базовых
        # классов по MRO, поэтому prevent_default() обязателен, иначе клик
        # переключит строку дважды.
        clicked = event.style.meta.get("option")
        if not (isinstance(clicked, int)
                and 0 <= clicked < len(self.decisions)):
            return
        event.stop()
        event.prevent_default()
        if self.decisions[clicked].verdict == "never":
            # Заблокированную строку нельзя подсветить штатно — показываем
            # причину запрета вручную, иначе клик по ней ничего не объяснит.
            self.post_message(self.SelectionHighlighted(self, clicked))
            return
        self.highlighted = clicked
        self.action_select()
