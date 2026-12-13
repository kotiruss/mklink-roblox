"""Текст одной строки списка проверки удаления."""
from __future__ import annotations

from rich.text import Text

from ..theme import COL_LINK, COL_LOCKED, COL_TEXT, VERDICT_BADGE, VERDICT_COLOR


def review_prompt(d) -> Text:
    """Бейдж вердикта, путь и пометка ссылки."""
    color = VERDICT_COLOR.get(d.verdict, "white")
    t = Text(no_wrap=True, overflow="ellipsis")
    if d.verdict == "never":
        t.append("⛔ ", style="bold red")
    t.append(f"{VERDICT_BADGE.get(d.verdict, '?'):<7}", style=f"bold {color}")
    t.append(str(d.path),
             style=COL_LOCKED if d.verdict == "never" else COL_TEXT)
    if d.cand.is_link:
        t.append("   ⟶ ссылка", style=f"italic {COL_LINK}")
    return t
