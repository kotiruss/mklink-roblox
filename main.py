import ctypes
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import config
from config import (PROJECT_ROOT, LOGS_DIR, AUTO_YES, SKIP_NUKE,
                    FORCE_MKLINK, FORCE_NO_MKLINK, get_mappings)
from logger import setup_logger, detach_console_handlers
from checks import PreFlightChecks
from process_manager import ProcessManager
from file_operations import FileOperations
from symlink_manager import SymlinkManager
from installer_manager import InstallerManager
from settings import load_settings
from cdn_check import check_cdn, reset_bad_channel

# ============================================================
# CLI FLAGS (локальные, config.py менять не нужно)
#   --uninstall  — удаление из командной строки (без TUI), только AUTO
#   --dry-run    — ничего не удалять, только показать план
# ============================================================
UNINSTALL_CLI = "--uninstall" in sys.argv
DRY_RUN = "--dry-run" in sys.argv

_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


# ============================================================
# HELPERS
# ============================================================
def ask_yes_no(question, auto=None):
    """Fallback yes/no для auto-режима и старых путей вызова."""
    use_auto = auto if auto is not None else AUTO_YES
    if use_auto:
        return True
    try:
        from rich.prompt import Confirm
        return Confirm.ask(question)
    except Exception:
        while True:
            ans = input(f"{question} (y/n): ").strip().lower()
            if ans in ("y", "yes"):
                return True
            if ans in ("n", "no"):
                return False
            print("Введите y или n")


def _on_rm_error(func, path, _exc):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _safe_rmtree(p: Path, logger=None) -> bool:
    """Удаляет папку/файл, повторяя попытку при блокировке/read-only.

    Ссылку (symlink/junction) снимает, НЕ трогая её цель: иначе очистка
    могла бы уйти в перенесённую папку на другом диске.
    """
    if not p or not _lstat_exists(p):
        return True
    if _is_reparse(p):
        for fn in (os.rmdir, os.unlink):
            try:
                fn(str(p))
                break
            except OSError:
                continue
        return not _lstat_exists(p)
    try:
        if not p.is_dir():
            os.chmod(str(p), stat.S_IWRITE)
            p.unlink()
            return not _lstat_exists(p)
    except OSError:
        pass
    for attempt in range(4):
        try:
            try:
                shutil.rmtree(str(p), onexc=_on_rm_error)
            except TypeError:
                shutil.rmtree(str(p), onerror=_on_rm_error)
        except Exception:
            pass
        if not _lstat_exists(p):
            return True
        if attempt < 3:
            time.sleep(0.4)
    if logger:
        logger.warning(f"[cleanup] не удалось удалить: {p}")
    return False


# Только безопасный кэш внутри %LOCALAPPDATA%\\Roblox.
# Логин Roblox Player (2026) — %LOCALAPPDATA%\\Roblox\\LocalStorage\\
# RobloxCookies.dat (DPAPI-шифрованные cookie сессии). Папку LocalStorage
# и *RobloxCookies.dat нельзя удалять/перемещать ни при какой очистке.
# rbx-storage* — кэш ассетов, logs — диагностика; их тоже не трогаем.
CACHE_DIRS = [
    "http", "Cache", "Crashpad", "Packages", "PlatformContent",
    "Downloads", "OTAPatchBackups", "RobloxPlayerInstaller",
    "Analytics",
]

# Явно защищённые папки: даже если случайно попадут в CACHE_DIRS,
# cleanup их не удалит.
PROTECTED_DIRS = {"LocalStorage", "rbx-storage", "rbx-storage-sc", "logs"}

SETTINGS_FILES = [
    "GlobalBasicSettings_13.xml",
    "GlobalSettings_13.xml",
    "GlobalBasicSettings_13_Studio.xml",
]


def _backup_settings(base: Path, logger=None):
    """Убирает в бэкап настройки/FFlags, которые могут ломать запуск.

    Roblox пересоздаёт их с нуля. Бэкап остаётся рядом в FixBackup_*,
    так что пользовательские FFlags и настройки не теряются безвозвратно.
    """
    items = []
    cs = base / "ClientSettings"
    if _lstat_exists(cs):
        items.append(cs)
    for name in SETTINGS_FILES:
        item = base / name
        if _lstat_exists(item):
            items.append(item)
    if not items:
        return
    backup = base / time.strftime("FixBackup_%Y%m%d_%H%M%S")
    try:
        backup.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        if logger:
            logger.warning(f"[cleanup] не удалось создать бэкап настроек {backup}: {e}")
        return
    for item in items:
        try:
            shutil.move(str(item), str(backup / item.name))
            if logger:
                logger.info(f"[cleanup] настройки перемещены в бэкап: {item.name}")
        except OSError as e:
            if logger:
                logger.warning(f"[cleanup] не удалось убрать {item}: {e}")


def _norm(p) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


def _lstat_exists(p: Path) -> bool:
    """exists() у битого симлинка даёт False — смотрим lstat."""
    try:
        os.lstat(str(p))
        return True
    except OSError:
        return False


def _is_reparse(p: Path) -> bool:
    try:
        return bool(getattr(os.lstat(str(p)), "st_file_attributes", 0) & _REPARSE)
    except OSError:
        return False


def _dir_nonempty(p: Path) -> bool:
    """Пустая папка не считается «данными». Нет доступа — считаем непустой."""
    try:
        with os.scandir(str(p)) as it:
            return next(it, None) is not None
    except OSError:
        return True


def cleanup(logger=None):
    temp = os.environ.get("TEMP")
    if temp:
        _safe_rmtree(Path(temp) / "Roblox", logger)

    localappdata = os.environ.get("LOCALAPPDATA")
    if localappdata:
        base = Path(localappdata) / "Roblox"
        for sub in CACHE_DIRS:
            if sub in PROTECTED_DIRS:
                continue
            _safe_rmtree(base / sub, logger)
        _backup_settings(base, logger)

    sysroot = os.environ.get("SystemRoot")
    if sysroot:
        prefetch = Path(sysroot) / "Prefetch"
        if prefetch.exists():
            for f in prefetch.glob("*ROBLOX*.pf"):
                _safe_rmtree(f, logger)

    # %APPDATA%\\Roblox и %ProgramData%\\Roblox целиком не удаляем:
    # там могут быть пользовательские данные/сессия, а не только кэш.


# ============================================================
# MAIN FIX WORKFLOW
# ============================================================
def run_fix(logger, do_mklink=False, skip_nuke=False,
            ask_func=None, auto_retry=True) -> bool:
    """
    do_mklink   — если False, выполняется ТОЛЬКО очистка (по умолчанию)
    skip_nuke   — пропустить очистку
    ask_func    — функция подтверждения (TUI: lambda: True, CLI: ask_yes_no)
    auto_retry  — предлагать ли переустановку при ошибке
    """
    if ask_func is None:
        ask_func = ask_yes_no

    settings = load_settings()
    mappings = get_mappings()

    preflight = PreFlightChecks(logger)
    process_mgr = ProcessManager(logger)
    file_ops = FileOperations(logger)
    symlink_mgr = SymlinkManager(logger)
    installer_mgr = InstallerManager(logger, settings.get("installer_dir"))

    # ---- общие проверки ----
    if not preflight.check_script_files(PROJECT_ROOT, skip_nuke):
        return False
    if not preflight.check_drives():
        return False

    if do_mklink:
        if not preflight.check_source_dirs():
            return False
        if not preflight.check_target_dirs():
            return False
        if not preflight.check_free_space():
            return False
        if not preflight.check_symlink_privileges():
            return False
        if not preflight.check_installer(installer_mgr.installer_path):
            return False

    logger.info("\n" + "=" * 60)
    logger.info("ALL CHECKS PASSED. PROCEEDING.")
    logger.info(f"Mode: {'CLEANUP + MKLINK' if do_mklink else 'CLEANUP ONLY'}")
    logger.info("=" * 60)

    # ---- STAGE 1: cleanup ----
    if not skip_nuke:
        logger.info("\n" + "=" * 60)
        logger.info("STAGE 1: CLEANUP")
        logger.info("=" * 60)
        # Сначала останавливаем Roblox: иначе процессы держат файлы кэша,
        # удаление молча пропускает их и очистка «не фиксит» ошибку.
        process_mgr.kill_processes()
        if not process_mgr.check_processes(after_nuke=True):
            process_mgr.kill_processes()
            if not process_mgr.check_processes(after_nuke=True):
                logger.error("Processes still running.")
                return False
        reset_bad_channel(logger)
        cleanup(logger)
        if not process_mgr.check_processes(after_nuke=True):
            logger.error("Roblox processes are running after cleanup.")
            process_mgr.kill_processes()
        check_cdn(logger)
    else:
        logger.info("Cleanup skipped.")

    # ---- STOP if no mklink ----
    if not do_mklink:
        logger.info("\n" + "=" * 60)
        logger.info("mklink DISABLED — symlink stage skipped.")
        logger.info("ONLY CLEANUP COMPLETED SUCCESSFULLY.")
        logger.info("=" * 60)
        return True

    # ---- STAGE 2: symlinks ----
    logger.info("\n" + "=" * 60)
    logger.info("STAGE 2: CREATE/UPDATE SYMLINKS")
    logger.info("=" * 60)
    for src, target in mappings:
        logger.info(f"  {src}  →  {target}")

    success = True
    for src, target in mappings:
        if not symlink_mgr.process_mapping(src, target, file_ops, ask_func):
            success = False
            logger.error(f"Failed: {src} -> {target}")

    # ---- STAGE 3: retry with installer ----
    if auto_retry and not success and installer_mgr.installer_path is not None:
        if ask_func("Errors detected. Reinstall Roblox and retry?"):
            logger.info("\n" + "=" * 60)
            logger.info("STAGE 3: REINSTALL AND RETRY")
            logger.info("=" * 60)
            success = installer_mgr.run_and_retry(
                mappings, file_ops, symlink_mgr, ask_func
            )

    logger.info("\n" + "=" * 60)
    logger.info("ALL OPERATIONS COMPLETED SUCCESSFULLY." if success
                else "SCRIPT FINISHED WITH ERRORS.")
    logger.info("=" * 60)
    return success


# ============================================================
# INSTALLER ONLY
# ============================================================
def run_installer_only(logger) -> bool:
    """
    Запускает УЖЕ скачанный установщик (скачивание — на старте TUI).
    Не перекачивает. Если файла нет или он пустой — безопасно пропускает.
    """
    settings = load_settings()
    mgr = InstallerManager(logger, settings.get("installer_dir"))
    path = mgr.installer_path

    if path is None or not path.exists():
        logger.warning("Установщик не найден (скачивание не удалось) — установка пропущена.")
        return False
    try:
        if path.stat().st_size == 0:
            logger.warning(f"Установщик {path.name} пустой — установка пропущена.")
            return False
    except OSError as e:
        logger.warning(f"Не удалось прочитать установщик {path}: {e} — установка пропущена.")
        return False

    return mgr.run_only()


# ============================================================
# UNINSTALL
#
# Порядок ВАЖЕН:
#   1. build_plan()  — скан всех дисков + реестр + профили + разбор ссылок.
#      Только чтение. Именно ДО bat: bat снимает симлинки, и после него
#      прочитать их цели (os.readlink) уже невозможно.
#   2. review_fn()   — пользователь отмечает, что удалять (TUI).
#      Без review_fn (CLI/--yes) берутся ТОЛЬКО вердикты AUTO.
#   3. bat           — стандартные пути + реестр + Prefetch.
#      Пропускается, если пользователь снял отметки со стандартных папок;
#      тогда процессы/реестр/Prefetch чистятся средствами Python.
#   4. remove_leftovers() — адресное удаление по уже построенному плану.
# ============================================================
def _bat_managed_paths():
    """Пути, которые Roblox_Total_Uninstall.bat удаляет безусловно."""
    env = os.environ
    out = [Path(r"C:\Program Files (x86)\Roblox"),
           Path(r"C:\Program Files\Roblox")]
    for var in ("LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "TEMP"):
        base = env.get(var)
        if base:
            out.append(Path(base) / "Roblox")
    return out


def _bat_conflicts(approved):
    """
    Стандартные пути, которые bat снёс бы, хотя пользователь их НЕ отметил.
    Пустые папки не в счёт (данных нет), ссылки и непустые папки — в счёт.
    """
    keys = {_norm(p) for p in approved}
    conflicts = []
    for p in _bat_managed_paths():
        if _norm(p) in keys:
            continue
        if not _lstat_exists(p):
            continue
        if _is_reparse(p) or _dir_nonempty(p):
            conflicts.append(p)
    return conflicts


def _python_side_cleanup(logger):
    """То, что делает bat помимо папок: процессы, реестр, Prefetch."""
    from uninstall_cleanup import remove_registry_keys, remove_prefetch
    ProcessManager(logger).kill_processes()
    remove_registry_keys(logger)
    remove_prefetch(logger)


def _run_uninstall_bat_file(logger, approved) -> bool:
    """
    Запускает bat, если это не противоречит выбору пользователя.
    Возвращает False только при реальной ошибке запуска/выполнения.
    """
    bat = next((p for p in (PROJECT_ROOT / "Roblox_Total_Uninstall.bat",
                            PROJECT_ROOT / "bat" / "Roblox_Total_Uninstall.bat")
                if p.exists()), None)

    if bat is None:
        logger.warning("Roblox_Total_Uninstall.bat не найден — чищу только средствами Python.")
        logger.warning("[uninstall] Реестр и Prefetch чищу средствами Python.")
        _python_side_cleanup(logger)
        return True

    conflicts = _bat_conflicts(approved)
    if conflicts:
        logger.warning("[uninstall] bat ПРОПУЩЕН: вы не отметили стандартные пути:")
        for p in conflicts:
            logger.warning(f"[uninstall]   {p}")
        logger.warning("[uninstall] bat удаляет их безусловно — уважаю ваш выбор.")
        logger.warning("[uninstall] Реестр и Prefetch чищу средствами Python.")
        _python_side_cleanup(logger)
        return True

    logger.info(f"Running: {bat}")
    logger.info("[uninstall] bat также чистит реестр и Prefetch "
                "(это вне списка проверки папок).")
    try:
        # вывод bat перехватываем и пишем в лог, а не в консоль поверх TUI;
        # stdin закрыт, чтобы bat не вешал процесс; /silent отключает
        # pause/timeout внутри bat (они падают при закрытом stdin)
        proc = subprocess.Popen(
            ["cmd", "/c", str(bat), "/silent"], cwd=str(PROJECT_ROOT),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="ignore",
        )
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                logger.info(f"[uninstall] {line}")
        return proc.wait() == 0
    except Exception as e:
        logger.error(f"Error running uninstall bat: {e}")
        return False


def run_uninstall_bat(logger, review_fn=None, dry_run=None) -> bool:
    """
    Полное удаление Roblox.

    review_fn — callable(decisions) -> list[Path] | None (None = отмена).
                Передаётся из TUI; вызывается в рабочем потоке.
    dry_run   — только показать план, ничего не удалять.
    """
    from uninstall_cleanup import build_plan, remove_leftovers, save_plan_report
    from safety import AUTO, ASK, NEVER

    if dry_run is None:
        dry_run = DRY_RUN
    settings = load_settings()

    # ---- 1. ПЛАН (только чтение, ДО bat) ----
    try:
        decisions, coverage = build_plan(settings, logger, PROJECT_ROOT)
    except Exception:
        logger.exception("Поиск кандидатов на удаление не удался — удаление отменено.")
        return False

    report = save_plan_report(decisions, coverage)
    if report:
        logger.info(f"[plan] Отчёт: {report}")

    if not decisions:
        logger.info("Следов Roblox не найдено — удалять нечего.")
        return True

    # ---- 2. ОТБОР ----
    if review_fn is not None:
        approved = review_fn(decisions)
        if approved is None:
            logger.info("Удаление отменено пользователем на этапе проверки.")
            return False
        if not approved:
            logger.info("Ничего не отмечено — удаление не выполнялось.")
            return False
    else:
        approved = [d.path for d in decisions if d.verdict == AUTO]
        ask_items = [d for d in decisions if d.verdict == ASK]
        for d in ask_items:
            logger.warning(f"[cleanup] Пропущено (нужно подтверждение): {d.path}")
            for r in d.reasons:
                logger.warning(f"[cleanup]        • {r}")
        if ask_items:
            logger.warning(f"[cleanup] Сомнительных путей: {len(ask_items)}. "
                           "Запустите TUI (без --yes) и решите по каждому.")
        for d in decisions:
            if d.verdict == NEVER:
                logger.info(f"[cleanup] Запрещено к удалению: {d.path}")

    # ---- 3. DRY-RUN ----
    if dry_run:
        logger.info("[dry-run] НИЧЕГО НЕ УДАЛЯЕТСЯ. Было бы удалено:")
        for p in approved:
            logger.info(f"[dry-run]   {p}")
        if not approved:
            logger.info("[dry-run]   (нечего удалять)")
        conflicts = _bat_conflicts(approved)
        if conflicts:
            logger.info("[dry-run] bat был бы пропущен из-за неотмеченных путей:")
            for p in conflicts:
                logger.info(f"[dry-run]   {p}")
            logger.info("[dry-run] реестр и Prefetch были бы почищены Python-ом.")
        else:
            logger.info("[dry-run] bat был бы запущен (стандартные пути + реестр + Prefetch).")
        save_plan_report(decisions, coverage, approved=approved)
        return True

    if not approved:
        logger.info("[cleanup] Уверенно опознанных остатков не найдено — удалять нечего.")
        save_plan_report(decisions, coverage, approved=[])
        return True

    # ---- 4. BAT ----
    bat_ok = _run_uninstall_bat_file(logger, approved)

    # ---- 5. АДРЕСНОЕ УДАЛЕНИЕ ПО ПЛАНУ ----
    logger.info("[cleanup] Удаление по проверенному плану...")
    try:
        left_ok = remove_leftovers(logger, settings, PROJECT_ROOT,
                                   approved=approved, decisions=decisions,
                                   coverage=coverage)
    except Exception:
        logger.exception("Ошибка адресного удаления остатков")
        return False

    return bat_ok and left_ok


def run_uninstall_cli(logger) -> bool:
    """
    Удаление без TUI. Экрана проверки нет, поэтому удаляются ТОЛЬКО
    уверенно опознанные пути (AUTO). Сомнительные (ASK) показываются
    в логе и пропускаются — для них нужен TUI.
    """
    if DRY_RUN:
        return run_uninstall_bat(logger, review_fn=None, dry_run=True)

    if not AUTO_YES:
        if not ask_yes_no("Удалить Roblox? Будут удалены только уверенно "
                          "опознанные папки (сомнительные — пропустятся)",
                          auto=False):
            logger.info("Удаление отменено пользователем.")
            return False

    return run_uninstall_bat(logger, review_fn=None, dry_run=False)


# ============================================================
# AUTO MODE
# ============================================================
def _resolve_mklink_for_auto(settings) -> bool:
    if FORCE_MKLINK:
        return True
    if FORCE_NO_MKLINK:
        return False
    return settings.get("mklink_enabled", False)


# ============================================================
# ENTRY POINT
# ============================================================
def main():
    logger = setup_logger()
    logger.info("=" * 60)
    logger.info(" RO BLOX FIX TOOL")
    logger.info("=" * 60)
    logger.info(f"Log file: {LOGS_DIR}")
    logger.info(f"Auto-confirm: {'YES' if AUTO_YES else 'NO'}")
    if UNINSTALL_CLI:
        logger.info("Mode: CLI UNINSTALL (только уверенно опознанные пути)")
    if DRY_RUN:
        logger.info("Mode: DRY-RUN (ничего не будет удалено)")

    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    logger.info(f"Running from venv: {'YES' if in_venv else 'NO (warning)'}")

    if not ctypes.windll.shell32.IsUserAnAdmin():
        logger.error("Administrator rights required.")
        time.sleep(3)
        sys.exit(1)

    # ---- CLI UNINSTALL (RobloxFix.bat --uninstall [--yes] [--dry-run]) ----
    if UNINSTALL_CLI:
        ok = run_uninstall_cli(logger)
        sys.exit(0 if ok else 1)

    # ---- AUTO MODE (RobloxFix.bat --yes) ----
    if AUTO_YES:
        settings = load_settings()
        do_mklink = _resolve_mklink_for_auto(settings)
        ok = run_fix(logger, do_mklink=do_mklink, skip_nuke=SKIP_NUKE)
        sys.exit(0 if ok else 1)

    # ---- TUI (Textual) ----
    try:
        from ui import RobloxFixApp
    except ImportError as e:
        logger.error(f"Не установлен textual: {e}. Запустите RobloxFix.bat.")
        time.sleep(3)
        sys.exit(1)

    # консольный вывод поверх TUI недопустим — только файл и RichLog
    detach_console_handlers(logger)

    settings = load_settings()
    app = RobloxFixApp(
        logger=logger,
        settings=settings,
        run_fix_fn=run_fix,
        run_install_fn=run_installer_only,
        run_uninstall_fn=run_uninstall_bat,
    )
    try:
        app.run()
    except Exception:
        logger.exception("TUI crashed")
        raise


if __name__ == "__main__":
    main()