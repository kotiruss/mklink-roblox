"""
Три вердикта: AUTO (удаляем молча), ASK (сомневаемся — спрашиваем, дефолт Нет),
NEVER (не удаляем никогда, показываем причину).

Правило AUTO: сильные маркеры + белая зона + отсутствие сомнений.
Зона — это не только шаблон пути: цель подтверждённой ссылки Roblox
(link_target) и явно настроенная пользователем цель (configured) тоже зона.
Temp-каталоги Roblox одноразовые — AUTO без требования маркеров.
Исключение из защиты медиа: ...\Videos\Roblox — записи клипов, созданные
самой игрой; их можно удалять вместе с остатками.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from .roblox_scan import (Candidate, NAME_TOKENS, STRONG_EVIDENCE, has_name_token,
                         key, local_drives, user_profiles)

AUTO, ASK, NEVER = "auto", "ask", "never"

HARD_SYSTEM = {
    "windows", "windows.old", "winsxs", "system32", "syswow64", "windowsapps",
    "driverstore", "system volume information", "$recycle.bin", "recovery",
    "config.msi", "$windows.~bt", "$windows.~ws", "boot", "efi", "msocache",
    "packages", "package cache", "perflogs",
}
SOFT_SYSTEM = {"program files", "program files (x86)", "programdata",
               "users", "public"}
DEV_DOCS = {"projects", "project", "repos", "repo", "source", "git", "dev",
            "desktop", "documents", "downloads", "проекты", "исходники",
            "рабочий стол"}
CLOUD = {"onedrive", "dropbox", "google drive", "googledrive", "yandexdisk",
         "яндекс.диск", "icloud", "mega"}

# пользовательские медиа: удалять не наше дело
USER_MEDIA = {"pictures", "videos", "music", "camera roll", "screenshots",
              "изображения", "видео", "музыка", "фотографии", "скриншоты"}
# ...\Videos\Roblox — записи клипов, созданные самой игрой, их удалять можно
VIDEO_CAPTURE_DIRS = {"videos", "видео"}
# данные браузера: rmdir по LevelDB ломает профиль
BROWSER_DIRS = {"chrome", "chromium", "microsoft edge", "mozilla", "firefox",
                "opera", "brave", "vivaldi", "yandexbrowser"}
# резервные копии редакторов/программ
BACKUP_DIRS = {"backups", "backup", "autosave", "autosaves"}
_FILE_BACKUP_RE = re.compile(
    r"\.(py|txt|json|log|bak|md|lua|xml|ini|cfg|zip|7z|rar|exe|dll)([-_.]|$)",
    re.IGNORECASE)

TEMP_DIRS = {"temp", "tmp"}

_ZONE_KEYS = ("target_client", "target_data", "target_versions",
              "versions_path", "roblox_client_path", "roblox_data_path")
_ZONES_CACHE: Optional[set] = None
_ZONES_SIG = None


@dataclass
class Decision:
    cand: Candidate
    verdict: str
    default_delete: bool
    reasons: List[str] = field(default_factory=list)

    @property
    def path(self) -> Path:
        return self.cand.path


def _known_zones(settings: dict) -> set:
    """Стандартные места Roblox на всех дисках и во всех профилях + настройки."""
    global _ZONES_CACHE, _ZONES_SIG
    sig = tuple(str(settings.get(k) or "") for k in _ZONE_KEYS)
    if _ZONES_CACHE is not None and sig == _ZONES_SIG:
        return _ZONES_CACHE

    zones = set()
    rel_root = ("program files (x86)\\roblox", "program files\\roblox",
                "roblox", "games\\roblox", "programs\\roblox",
                "programdata\\roblox")
    rel_prof = ("appdata\\local\\roblox", "appdata\\roaming\\roblox",
                "appdata\\local\\temp\\roblox", "appdata\\local\\robloxstudio",
                "videos\\roblox")
    try:
        drives = local_drives()
    except Exception:
        drives = [f"{c}:\\" for c in "CDEFGHIJKLMNOPQRSTUVWXYZ"]
    for d in drives:
        for rel in rel_root:
            zones.add(key(Path(d) / rel))
    try:
        profiles = user_profiles()
    except Exception:
        profiles = []
    for prof in profiles:
        for rel in rel_prof:
            zones.add(key(prof / rel))
    for k in _ZONE_KEYS:
        v = settings.get(k)
        if v:
            zones.add(key(Path(v)))

    _ZONES_CACHE, _ZONES_SIG = zones, sig
    return zones


def _protected_ancestors(project_root: Path) -> List[Path]:
    env = os.environ
    sd = (env.get("SystemDrive") or (Path(__file__).resolve().drive or "C:")).rstrip("\\/")
    home = Path(env.get("USERPROFILE") or f"{sd}/Users/Default")
    return [
        project_root,
        Path(env.get("SystemRoot") or f"{sd}/Windows"),
        home,
        Path(f"{sd}/Users"),
        Path(env.get("ProgramFiles") or f"{sd}/Program Files"),
        Path(env.get("ProgramFiles(x86)") or f"{sd}/Program Files (x86)"),
        Path(env.get("ProgramData") or f"{sd}/ProgramData"),
    ]


def _is_browser_data(parts) -> bool:
    for x in parts:
        if "indexeddb" in x or x.endswith(".leveldb"):
            return True
    return "user data" in parts and bool(BROWSER_DIRS & set(parts))


def _is_backup(p: Path, parts) -> bool:
    return bool(BACKUP_DIRS & set(parts)) or bool(_FILE_BACKUP_RE.search(p.name))


def _is_video_capture(p: Path, parts) -> bool:
    """...\\Videos\\Roblox — папка записей/клипов Roblox, а не ваши медиа."""
    return (len(parts) >= 2
            and parts[-2] in VIDEO_CAPTURE_DIRS
            and any(t in p.name.lower() for t in NAME_TOKENS))


def _hard_block(p: Path, parts, project_root: Path):
    """Общие запреты для classify() и final_guard(). None = можно дальше."""
    if not p.drive or not parts:
        return "корень диска"
    if str(p).startswith("\\\\"):
        return "сетевой путь (UNC) — удаление необратимо, может задеть общий ресурс"
    hard = HARD_SYSTEM & set(parts)
    if hard:
        return (f"системная область: {', '.join(sorted(hard))} — "
                f"здесь не установка, а компоненты ОС")
    if _is_browser_data(parts):
        return ("данные браузера (IndexedDB/профиль) — удаляйте через настройки "
                "браузера, rmdir ломает базу профиля")
    if _is_backup(p, parts):
        return ("резервная копия файла/редактора, а не установка Roblox — "
                "совпало только имя")
    if USER_MEDIA & set(parts) and not _is_video_capture(p, parts):
        return ("пользовательские скриншоты/записи/музыка — это ваши файлы, "
                "а не файлы игры; удалите вручную через Проводник, если нужно")
    pr = key(project_root)
    low = key(p)
    if low == pr or low.startswith(pr + os.sep):
        return "папка самого RobloxFix — самоудаление запрещено"
    for prot in _protected_ancestors(project_root):
        k = key(prot)
        if low == k or k.startswith(low + os.sep):
            return f"это родитель защищённого пути {prot}"
    return None


def classify(c: Candidate, settings: dict, project_root: Path) -> Decision:
    p = c.path
    parts = [x.lower() for x in p.parts[1:]]      # без "C:\"
    low = key(p)

    block = _hard_block(p, parts, project_root)
    if block:
        return Decision(c, NEVER, False, [block])
    if "uwp" in c.evidence:
        return Decision(c, NEVER, False,
                        ["UWP-версия: удалять через Параметры или "
                         "Remove-AppxPackage, не rmdir"])

    # ---------- ссылка ----------
    if c.is_link:
        why = ["mklink/junction: удаляется только ссылка, данные цели не трогаются"]
        if "broken_link" in c.evidence:
            why.append("ссылка битая (цель не существует)")
        return Decision(c, AUTO, True, why)

    # ---------- записи Roblox в Videos ----------
    if _is_video_capture(p, parts):
        return Decision(c, AUTO, True,
                        ["папка записей Roblox (Videos\\Roblox) — клипы игры, "
                         "их можно удалить вместе с остатками"])

    # ---------- Temp: одноразовые данные ----------
    if (TEMP_DIRS & set(parts) and has_name_token(p)
            and not (DEV_DOCS & set(parts))
            and "user_content" not in c.evidence):
        return Decision(c, AUTO, True,
                        ["временная папка Roblox в Temp — одноразовые данные"])

    # ---------- ASK / AUTO ----------
    strong = bool(c.evidence & STRONG_EVIDENCE)
    zone = (low in _known_zones(settings)
            or "link_target" in c.evidence
            or "configured" in c.evidence)
    doubts: List[str] = []

    if not has_name_token(p):
        doubts.append("имя папки не похоже на Roblox (кастомная цель mklink?)")
    if DEV_DOCS & set(parts):
        doubts.append("похоже на рабочую папку/проект пользователя, а не на установку")
    if CLOUD & set(parts):
        doubts.append("облачная синхронизация — удаление уйдёт в облако")
    if "user_content" in c.evidence:
        doubts.append("внутри пользовательские файлы .rbxl/.rbxm — они будут удалены")
    if "fflags" in c.evidence:
        doubts.append("внутри ClientSettings\\ClientAppSettings.json — ваши FFlags")
    if not zone:
        doubts.append("нестандартное расположение (вне известных зон Roblox)")
    if SOFT_SYSTEM & set(parts) and not zone:
        doubts.append("внутри системной папки, но не в стандартном месте Roblox")
    if not strong:
        doubts.append("нет исполняемых файлов/маркеров установки — "
                      "только имя или запись реестра")
    if not (c.evidence & {"exe", "versions", "client_layout"}) and \
            not ({"settings", "data_layout"} <= c.evidence):
        if "installer" in c.evidence:
            doubts.append("это только скачанный установщик, не установленный клиент")

    try:
        cur = Path(os.environ.get("USERPROFILE", "")).name.lower()
        i = parts.index("users")
        if cur and parts[i + 1] != cur:
            doubts.append(f"профиль другого пользователя: {parts[i + 1]}")
    except (ValueError, IndexError):
        pass

    if not strong and "name" in c.evidence:
        doubts.append("признаки Roblox не в корне папки — возможно, Roblox лежит глубже")

    if strong and zone and not doubts:
        why = "стандартная зона + подтверждённые файлы Roblox"
        if "link_target" in c.evidence:
            why = "цель подтверждённой ссылки Roblox + маркеры на месте"
        return Decision(c, AUTO, True, [why])
    return Decision(c, ASK, False,
                    doubts or ["недостаточно данных для автоматического решения"])


def final_guard(p: Path, project_root: Path) -> bool:
    """Последний рубеж перед rmtree — даже для одобренного пользователем пути."""
    parts = [x.lower() for x in p.parts[1:]]
    return _hard_block(p, parts, project_root) is None