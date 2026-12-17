"""Проверка Roblox CDN и сброс локальных причин ошибки критических настроек.

Ошибка «Failed to download or apply critical settings» возникает, когда клиент
не может получить настройки с clientsettingscdn.roblox.com или применить их.
Помимо битого кэша/настроек, её вызывает неверный канал в реестре
(HKCU\\SOFTWARE\\ROBLOX Corporation\\Environments\\RobloxPlayer\\Channel):
клиент получает HTTP 403 на каждый запрос, и обычная очистка кэша не помогает.
"""
from __future__ import annotations

import subprocess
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
_CHANNEL_KEY = (
    r"SOFTWARE\ROBLOX Corporation\Environments\RobloxPlayer\Channel"
)
_LIVE_CHANNELS = {"live", "production"}


def reset_bad_channel(logger=None):
    """Сбрасывает не-LIVE канал Roblox Player в LIVE.

    Возвращает True, если что-то было исправлено. Ошибки доступа не мешают
    работе: просто пропускаем.
    """
    try:
        import winreg
    except ImportError:
        return False
    fixed = False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _CHANNEL_KEY, 0,
            winreg.KEY_READ | winreg.KEY_SET_VALUE,
        ) as key:
            i = 0
            values = []
            while True:
                try:
                    name, data, _typ = winreg.EnumValue(key, i)
                except OSError:
                    break
                i += 1
                values.append((name, data))
            for name, data in values:
                if not isinstance(data, str):
                    continue
                channel = data.strip()
                if channel and channel.lower() not in _LIVE_CHANNELS:
                    try:
                        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, "LIVE")
                        fixed = True
                        if logger:
                            logger.warning(
                                f"[cdn] канал Roblox '{channel}' сброшен в LIVE "
                                f"(ключ {name})"
                            )
                    except OSError as e:
                        if logger:
                            logger.warning(f"[cdn] не удалось сбросить канал: {e}")
    except FileNotFoundError:
        pass
    except OSError:
        pass
    return fixed


def flush_dns():
    try:
        r = subprocess.run(
            ["ipconfig", "/flushdns"], capture_output=True, text=True,
            timeout=15,
        )
        return r.returncode == 0
    except Exception:
        return False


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
                    f"[cdn] попытка {attempt}/{attempts} не удалась ({last_err}); "
                    "сбрасываю DNS-кэш..."
                )
            flush_dns()
            time.sleep(1.5)
    if logger:
        logger.error(
            f"[cdn] Roblox settings CDN недоступен ({last_err}). "
            "Проверьте VPN/прокси, файрвол, DNS или связь с провайдером."
        )
    return False
