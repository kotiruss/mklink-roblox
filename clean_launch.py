"""Точка входа: очистка кэша Roblox + запуск свежего клиента.

Тонкая обёртка для Roblox_Clean_Launch.bat и прямого запуска из корня.
Вся логика — в src/robloxfix/clean_launch.py и src/robloxfix/core/cleanup_core.py.
"""
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from robloxfix.clean_launch import main  # noqa: E402

if __name__ == "__main__":
    main()
