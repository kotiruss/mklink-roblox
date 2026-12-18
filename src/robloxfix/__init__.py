"""Roblox Fix Tool: очистка кэша, mklink-перенос и запуск Roblox.

Структура пакета:
  * config.py, settings.py — настройки, пути и обнаружение Roblox;
  * core/     — ядро: cleanup_core, checks, safety, roblox_scan, file_operations,
                symlink_manager, process_manager, logger, cdn_check,
                install_detect, uninstall_cleanup;
  * services/ — загрузка установщика (downloader, installer_manager);
  * ui/       — Textual TUI (actions, screens, review, dialogs);
  * main.py   — CLI/TUI-точка входа; clean_launch.py — очистка + запуск клиента.

Точки входа в корне проекта (main.py, clean_launch.py) — тонкие обёртки,
которые добавляют src/ в sys.path и вызывают этот пакет.
"""
