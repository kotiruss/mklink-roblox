"""Модальные диалоги TUI."""
from __future__ import annotations

from .confirm import ConfirmScreen
from .number import NumberInputScreen
from .warning import WarningInstalledScreen

__all__ = ["ConfirmScreen", "NumberInputScreen", "WarningInstalledScreen"]
