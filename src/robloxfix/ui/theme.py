"""Палитра и подписи вердиктов, общие для всех экранов TUI."""
from __future__ import annotations

VERDICT_COLOR = {"auto": "green", "ask": "yellow", "never": "red"}
VERDICT_BADGE = {"auto": "АВТО", "ask": "ВОПРОС", "never": "ЗАПРЕТ"}
VERDICT_TAG = {"auto": "авто", "ask": "вопрос", "never": "запрет"}

COL_TEXT = "#e6edf3"
COL_MUTED = "#9aa4b2"
COL_LOCKED = "#6b7280"
COL_LINK = "#58a6ff"

COL_SELECTED_BG = "#1b4630"
COL_SELECTED_BG_CURSOR = "#2a6b45"
