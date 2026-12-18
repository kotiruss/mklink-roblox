"""Проверка доступности Roblox settings CDN (только чтение).

Модуль не меняет реестр, DNS, сетевые адаптеры и VPN-настройки: только
HTTP-запрос и запись в лог. Никаких ipconfig /flushdns и подобных команд.
"""
from __future__ import annotations

import time
import urllib.error
import urllib.request

SETTINGS_URL = (
    "https://clientsettingscdn.roblox.com/v2/settings/application/PCDesktopClient"
)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def _fetch(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read(2048)


def check_cdn(logger=None, attempts=2, timeout=7):
    """Проверяет доступность CDN настроек. Не блокирует запуск при неудаче."""
    last_err = None
    for attempt in range(1, attempts + 1):
        try:
            code, _body = _fetch(SETTINGS_URL, timeout=timeout)
            if logger:
                logger.info(f"[cdn] Roblox settings CDN доступен (HTTP {code}).")
            return True
        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code} {e.reason}"
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
        if attempt < attempts:
            if logger:
                logger.warning(
                    f"[cdn] попытка {attempt}/{attempts} не удалась ({last_err})"
                )
            time.sleep(1.5)
    if logger:
        logger.error(
            f"[cdn] Roblox settings CDN недоступен ({last_err}). "
            "Проверьте VPN/прокси, файрвол, DNS или связь с провайдером."
        )
    return False
