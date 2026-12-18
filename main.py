"""Точка входа: python main.py [--yes|--uninstall|--dry-run|...].

Код приложения живёт в пакете src/robloxfix. Эта обёртка нужна, чтобы
запуск из корня проекта (RobloxFix.bat, preflight-проверка main.py)
работал без установки пакета.
"""
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from robloxfix.main import main  # noqa: E402

if __name__ == "__main__":
    main()
