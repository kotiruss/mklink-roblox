"""
Удаление остатков Roblox, которые не трогает Roblox_Total_Uninstall.bat:
mklink-симлинки, их цели на других дисках, старые/переименованные цели,
данные других профилей и нестандартные папки.

Схема (принцип «сканируем широко — удаляем узко»):
    1. build_plan()       — roblox_scan.discover() + safety.classify(),
                            ТОЛЬКО ЧТЕНИЕ, ничего не удаляется.
    2. ревью              — пользователь отмечает, что удалять (TUI).
    3. remove_leftovers() — удаляет строго по одобренному плану.

Правила безопасности:
  * симлинк/junction удаляется ТОЛЬКО как ссылка (rmdir/unlink); содержимое
    цели через неё никогда не обходится;
  * удаляются только пути из плана с вердиктом AUTO или одобренные ASK;
    NEVER не удаляется даже если пользователь его передал;
  * перед каждым rmtree срабатывает safety.final_guard();
  * план строится ДО запуска .bat: bat снимает симлинки, и после него
    прочитать их цели (os.readlink) уже невозможно;
  * verify идёт ПО ИСПОЛНЕННОМУ ПЛАНУ: после снятия ссылок мелкий скан
    целей уже не видит и раньше бодро рапортовал «чисто».

Совместимость: remove_leftovers(logger, settings) по-прежнему работает —
в этом режиме удаляются только уверенно опознанные (AUTO) пути.
"""
from __future__ import annotations

import inspect
import json
import os
import shutil
import stat
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from ..config import PROJECT_ROOT, LOGS_DIR
from .roblox_scan import (discover, key as _key,
                         is_link as _is_link, exists_any as _exists_any,
                         DEFAULT_SECONDS_PER_DRIVE, MAX_SECONDS_PER_DRIVE)
from .safety import classify, final_guard, AUTO, ASK, NEVER

_HAS_ONEXC = "onexc" in inspect.signature(shutil.rmtree).parameters

# Ключи, которые чистит шаг [8] в bat + протокол roblox-player/roblox,
# про который bat не знает (он переживает удаление и указывает на мёртвый exe).
REG_KEYS = [
    ("HKCU", r"Software\Roblox"),
    ("HKLM", r"SOFTWARE\Roblox"),
    ("HKLM", r"SOFTWARE\WOW6432Node\Roblox"),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Roblox"),
    ("HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Roblox"),
    ("HKLM", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Roblox"),
    ("HKCU", r"Software\Classes\roblox-player"),
    ("HKCU", r"Software\Classes\roblox"),
    ("HKLM", r"SOFTWARE\Classes\roblox-player"),
    ("HKLM", r"SOFTWARE\Classes\roblox"),
]

# Покрытие последнего скана: [(диск, "full"/"timeout", найдено), ...]
_LAST_COVERAGE: List[Tuple[str, str, int]] = []


# ============================================================
# HELPERS
# ============================================================
def _norm(p) -> str:
    return _key(Path(str(p)))


def last_coverage() -> List[Tuple[str, str, int]]:
    """Покрытие последнего build_plan() — для показа в интерфейсе."""
    return list(_LAST_COVERAGE)


def _remove_link(p: Path) -> bool:
    """Снимает ссылку, НЕ трогая содержимое цели."""
    for fn in (os.rmdir, os.unlink):
        try:
            fn(str(p))
            return True
        except OSError:
            continue
    r = subprocess.run(f'rmdir "{p}"', shell=True, capture_output=True, text=True)
    return r.returncode == 0 and not _exists_any(p)


def _on_rm_error(func, path, _exc):
    """
    Обработчик ошибок shutil.rmtree (подходит и для onerror, и для onexc).
    Если проблемный путь — ссылка, снимаем её как ссылку и НИКОГДА не
    делаем chmod по цели (chmod ушёл бы внутрь чужой папки).
    """
    try:
        pp = Path(path)
        if _is_link(pp):
            _remove_link(pp)
            return
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _rmtree_once(p: Path):
    if _HAS_ONEXC:
        shutil.rmtree(str(p), onexc=_on_rm_error)      # Python 3.12+
    else:
        shutil.rmtree(str(p), onerror=_on_rm_error)


def _remove_tree(p: Path) -> bool:
    """
    Рекурсивное удаление реальной папки.
    shutil.rmtree не спускается внутрь junction/symlink, fallback
    rmdir /s /q на современной Windows тоже снимает их как ссылки.
    Плюс явная защита от вызова на ссылке.
    """
    if _is_link(p):
        return _remove_link(p)
    for _ in range(3):
        _rmtree_once(p)
        if not _exists_any(p):
            return True
        time.sleep(1)
    if _is_link(p):                      # мог стать ссылкой между попытками
        return _remove_link(p)
    subprocess.run(f'rmdir /s /q "{p}"', shell=True, capture_output=True, text=True)
    return not _exists_any(p)


def remove_registry_keys(logger) -> None:
    """Аналог шага [8] bat + ключи протокола. Доступен и когда bat пропущен."""
    for hive, sub in REG_KEYS:
        full = f"{hive}\\{sub}"
        try:
            r = subprocess.run(f'reg delete "{full}" /f', shell=True,
                               capture_output=True, text=True)
        except Exception as e:
            logger.warning(f"[cleanup] Реестр {full}: {e}")
            continue
        if r.returncode == 0:
            logger.info(f"[cleanup] Реестр удалён: {full}")


def remove_prefetch(logger) -> None:
    """Аналог шага [7] bat."""
    sd = (os.environ.get("SystemDrive") or (Path(__file__).resolve().drive or "C:")).rstrip("\\/")
    pf = Path(os.environ.get("SystemRoot") or f"{sd}/Windows") / "Prefetch"
    try:
        for f in pf.glob("*ROBLOX*.pf"):
            try:
                f.unlink()
                logger.info(f"[cleanup] Prefetch удалён: {f.name}")
            except OSError:
                pass
    except OSError:
        pass


# ============================================================
# PLAN (только чтение)
# ============================================================
def build_plan(settings: dict, logger, project_root=None, deep: bool = True,
               seconds_per_drive=None, max_depth: int = 6):
    """
    Сканирует диски/реестр/профили и классифицирует кандидатов.
    НИЧЕГО НЕ УДАЛЯЕТ. Возвращает (decisions, coverage).
    Вызывать ДО запуска Roblox_Total_Uninstall.bat.
    Бюджет скана: settings["uninstall_scan_seconds"] (по умолчанию 90 с/диск).
    """
    global _LAST_COVERAGE
    settings = settings or {}
    root = Path(project_root or PROJECT_ROOT)
    if seconds_per_drive is None:
        try:
            seconds_per_drive = float(settings.get("uninstall_scan_seconds")
                                      or DEFAULT_SECONDS_PER_DRIVE)
        except (TypeError, ValueError):
            seconds_per_drive = DEFAULT_SECONDS_PER_DRIVE
    # Ограничиваем бюджет, чтобы «Полное удаление» не висело минутами
    # (в старых settings.json могло остаться 90-180 сек/диск).
    try:
        seconds_per_drive = max(1.0, min(float(seconds_per_drive),
                                         MAX_SECONDS_PER_DRIVE))
    except (TypeError, ValueError):
        seconds_per_drive = DEFAULT_SECONDS_PER_DRIVE

    cands, coverage = discover(settings, logger, deep=deep,
                               seconds_per_drive=seconds_per_drive,
                               max_depth=max_depth)
    _LAST_COVERAGE = list(coverage)

    decisions = [classify(c, settings, root) for c in cands]
    order = {AUTO: 0, ASK: 1, NEVER: 2}
    decisions.sort(key=lambda d: (order.get(d.verdict, 3), str(d.path).lower()))

    if logger:
        n_auto = sum(1 for d in decisions if d.verdict == AUTO)
        n_ask = sum(1 for d in decisions if d.verdict == ASK)
        n_never = sum(1 for d in decisions if d.verdict == NEVER)
        logger.info(f"[plan] Кандидатов: {len(decisions)} "
                    f"(авто: {n_auto}, вопрос: {n_ask}, запрет: {n_never})")
        for d in decisions:
            kind = "ссылка" if d.cand.is_link else "папка"
            logger.info(f"[plan] {d.verdict.upper():5} ({kind}) {d.path}")
            # детали — в DEBUG: иначе сотни строк тормозят TUI
            for r in d.reasons:
                logger.debug(f"[plan]        • {r}")
            logger.debug(f"[plan]        признаки: {sorted(d.cand.evidence)}")
            logger.debug(f"[plan]        источники: {sorted(d.cand.sources)}")
            if d.cand.link_target:
                logger.debug(f"[plan]        → цель ссылки: {d.cand.link_target}")
        for drive, status, found in coverage:
            if status != "full":
                logger.warning(f"[plan] Диск {drive} обойдён НЕ полностью ({status}, "
                               f"{seconds_per_drive:.0f} с) — возможны пропуски. "
                               f"Найдено: {found}")
            else:
                logger.info(f"[plan] Диск {drive} обойдён полностью, найдено: {found}")
    return decisions, coverage


def collect_leftovers(settings: dict) -> List[Path]:
    """Legacy-обёртка: список уверенно опознанных остатков (только AUTO)."""
    decisions, _ = build_plan(settings, logger=None, deep=False)
    return [d.path for d in decisions if d.verdict == AUTO]


def save_plan_report(decisions, coverage, approved=None,
                     deleted=None, failed=None) -> Optional[Path]:
    """Пишет аудит-отчёт в logs/uninstall_{plan,result}_*.json."""
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        suffix = "result" if (deleted is not None or failed is not None) else "plan"
        p = LOGS_DIR / f"uninstall_{suffix}_{datetime.now():%Y%m%d_%H%M%S_%f}.json"
        data = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "stage": suffix,
            "coverage": [{"drive": d, "status": s, "found": n} for d, s, n in coverage],
            "approved": [str(x) for x in (approved or [])],
            "deleted": [str(x) for x in (deleted or [])],
            "failed": [str(x) for x in (failed or [])],
            "candidates": [
                {
                    "path": str(d.path),
                    "verdict": d.verdict,
                    "default_delete": d.default_delete,
                    "is_link": d.cand.is_link,
                    "link_target": str(d.cand.link_target) if d.cand.link_target else None,
                    "evidence": sorted(d.cand.evidence),
                    "sources": sorted(d.cand.sources),
                    "reasons": list(d.reasons),
                }
                for d in decisions
            ],
        }
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return p
    except Exception:
        return None


# ============================================================
# DELETE
# ============================================================
def remove_leftovers(logger, settings: dict, project_root=None,
                     approved: Optional[Iterable] = None,
                     dry_run: bool = False,
                     decisions=None, coverage=None) -> bool:
    """
    Удаляет остатки по плану.

    decisions — уже построенный план (ДО запуска bat). Если None — строится
                заново (медленнее, и bat уже мог снять ссылки).
    approved  — список путей, одобренных пользователем.
                None = автономный режим: удаляем ТОЛЬКО вердикт AUTO.
    dry_run   — ничего не удалять, только показать, что было бы удалено.
    """
    settings = settings or {}
    root = Path(project_root or PROJECT_ROOT)

    if decisions is None:
        decisions, coverage = build_plan(settings, logger, root)
    coverage = coverage if coverage is not None else last_coverage()

    # ---- отбор целей ----
    if approved is None:
        chosen = [d for d in decisions if d.verdict == AUTO]
        for d in decisions:
            if d.verdict == ASK:
                logger.warning(f"[cleanup] Пропущено (нужно подтверждение): {d.path}")
    else:
        keys = {_norm(x) for x in approved}
        chosen = [d for d in decisions if _norm(d.path) in keys]
        missing = keys - {_norm(d.path) for d in chosen}
        for m in sorted(missing):
            logger.warning(f"[cleanup] Одобренный путь отсутствует в плане, пропуск: {m}")

    targets = []
    for d in chosen:
        if d.verdict == NEVER:
            logger.error(f"[cleanup] ЗАПРЕЩЕНО (NEVER): {d.path} — {'; '.join(d.reasons)}")
            continue
        targets.append(d)

    if not targets:
        logger.info("[cleanup] Удалять нечего — остатков не найдено.")
        return True

    logger.info(f"[cleanup] К удалению принято: {len(targets)}")
    for d in targets:
        logger.info(f"[cleanup]   {d.verdict.upper():5} {d.path}")

    if dry_run:
        for d in targets:
            logger.info(f"[dry-run] было бы удалено: {d.path}")
        save_plan_report(decisions, coverage, approved=[d.path for d in targets])
        return True

    ok = True
    deleted: List[Path] = []
    failed: List[Path] = []

    # ---- 1) сначала ВСЕ ссылки: содержимое целей не затрагивается ----
    for d in targets:
        p = d.path
        if not _exists_any(p) or not _is_link(p):
            continue
        if not final_guard(p, root):
            logger.error(f"[cleanup] ЗАПРЕТ (final_guard): {p}")
            failed.append(p)
            ok = False
            continue
        if _remove_link(p):
            logger.info(f"[cleanup] Удалён симлинк: {p}"
                        + (f"  (цель {d.cand.link_target} не тронута)"
                           if d.cand.link_target else ""))
            deleted.append(p)
        else:
            logger.error(f"[cleanup] Не удалось удалить симлинк: {p}")
            failed.append(p)
            ok = False

    # ---- 2) затем реальные папки (в т.ч. цели mklink на других дисках) ----
    for d in targets:
        p = d.path
        if not _exists_any(p):
            continue                      # уже удалено на шаге 1
        if _is_link(p):
            continue                      # ссылка не снялась — выше уже ошибка
        if not p.is_dir():
            logger.info(f"[cleanup] Пропуск (не папка): {p}")
            continue
        if not final_guard(p, root):
            logger.error(f"[cleanup] ЗАПРЕТ (final_guard): {p}")
            failed.append(p)
            ok = False
            continue
        logger.info(f"[cleanup] Удаляю папку: {p}")
        if _remove_tree(p):
            logger.info(f"[cleanup] [OK] Удалено: {p}")
            deleted.append(p)
        else:
            logger.error(f"[cleanup] Не удалось удалить (занято процессом?): {p}")
            failed.append(p)
            ok = False

    report = save_plan_report(decisions, coverage,
                              approved=[d.path for d in targets],
                              deleted=deleted, failed=failed)
    if report:
        logger.info(f"[cleanup] Отчёт: {report}")

    verify_leftovers(logger, settings, root, decisions=decisions)
    return ok


# ============================================================
# VERIFY
# ============================================================
def verify_leftovers(logger, settings: dict, project_root=None, decisions=None):
    """
    Проверка ПОСЛЕ удаления. Главное — пройтись по исполненному плану:
    после снятия ссылок цели больше не находятся мелким сканом, и раньше
    verify рапортовал «чисто», оставляя цель mklink на диске.
    Ничего не удаляет.
    """
    root = Path(project_root or PROJECT_ROOT)
    remaining = []
    seen = set()

    for d in (decisions or []):
        if d.verdict == NEVER:
            continue
        if _exists_any(d.path):
            remaining.append((d.verdict, d.path))
            seen.add(_norm(d.path))

    try:
        cands, _ = discover(settings, logger, deep=False)
        for c in cands:
            d = classify(c, settings, root)
            if d.verdict == NEVER:
                continue
            if _norm(d.path) not in seen:
                remaining.append((d.verdict, d.path))
                seen.add(_norm(d.path))
    except Exception as e:
        logger.warning(f"[verify] Повторная проверка не удалась: {e}")

    if remaining:
        logger.warning(f"[verify] Остались следы Roblox: {len(remaining)}")
        for verdict, path in remaining:
            logger.warning(f"[verify]   {verdict.upper():5} {path}")
        logger.warning("[verify] Часть требует подтверждения — запустите "
                       "удаление ещё раз и отметьте нужное.")
    else:
        logger.info("[verify] По плану и в стандартных местах следов не осталось. "
                    "Полный скан дисков при проверке не выполнялся.")
    return remaining