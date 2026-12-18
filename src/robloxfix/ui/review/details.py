"""Сводка и панель подробностей на экране проверки удаления."""
from __future__ import annotations

from rich.markup import escape

from ..theme import VERDICT_COLOR


def build_summary(total: int, counts, coverage) -> str:
    n_auto, n_ask, n_never, n_sel = counts
    text = (f"Найдено: {total}   ·   авто: {n_auto}   "
            f"вопрос: {n_ask}   запрет: {n_never}   ·   "
            f"[bold green]к удалению отмечено: {n_sel}[/bold green]")
    for drive, status, found in coverage:
        if status != "full":
            text += (f"\n[yellow]⚠ Диск {drive} обойдён не полностью "
                     f"({status}) — возможны пропуски.[/yellow]")
    return text


def write_details(log, d) -> None:
    """Показать в RichLog причину и признаки решения по одному пути."""
    log.clear()
    color = VERDICT_COLOR.get(d.verdict, "white")
    log.write(f"[bold {color}]{escape(str(d.path))}[/bold {color}]")
    if d.cand.is_link:
        tgt = str(d.cand.link_target) if d.cand.link_target else "(неизвестна)"
        log.write(f"[cyan]Это ссылка.[/cyan] Цель: {escape(tgt)}")
        log.write("Удаляется только сама ссылка — данные цели не трогаются "
                  "(цель показана отдельной строкой в списке).")
    log.write(f"Признаки: {escape(', '.join(sorted(d.cand.evidence)) or 'нет')}")
    log.write(f"Откуда найден: {escape(', '.join(sorted(d.cand.sources)) or 'нет')}")
    for r in d.reasons:
        log.write(f"  • {escape(r)}")
    if d.verdict == "never":
        log.write("[red]⛔ Заблокировано: снятие/установка галочки недоступны.[/red]")
