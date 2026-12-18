import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Пакет лежит в src/robloxfix — добавляем src в путь для unittest/pytest.
_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from robloxfix import main
from robloxfix.core.cleanup_core import _is_reparse, _lstat_exists


def _make_junction(link: Path, target: Path):
    """Создаёт junction link -> target (Windows, stdlib)."""
    import _winapi
    _winapi.CreateJunction(str(target), str(link))


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="mklink_test_", dir=str(main.PROJECT_ROOT)))
        self.local = self.root / "LocalAppData"
        self.roaming = self.root / "Roaming"
        self.programdata = self.root / "ProgramData"
        self.temp = self.root / "Temp"
        self.systemroot = self.root / "Windows"
        for p in (self.local, self.roaming, self.programdata, self.temp,
                  self.systemroot / "Prefetch"):
            p.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _env(self):
        return {
            "LOCALAPPDATA": str(self.local),
            "APPDATA": str(self.roaming),
            "PROGRAMDATA": str(self.programdata),
            "TEMP": str(self.temp),
            "SystemRoot": str(self.systemroot),
        }

    def test_safe_rmtree_removes_readonly_tree(self):
        d = self.root / "cache"
        f = d / "sub" / "file.bin"
        f.parent.mkdir(parents=True)
        f.write_bytes(b"x")
        os.chmod(str(f), 0o444)
        self.assertTrue(main._safe_rmtree(d))
        self.assertFalse(d.exists())

    def test_cleanup_removes_everything_except_login_settings_and_install(self):
        base = self.local / "Roblox"
        base.mkdir()

        # Всё, что не настройки/логин/установка/плагины — должно удаляться.
        caches = [
            "http", "Cache", "Crashpad", "Packages", "PlatformContent",
            "Downloads", "OTAPatchBackups", "RobloxPlayerInstaller",
            "Analytics", "rbx-storage", "rbx-storage-sc", "logs",
            "SomeFutureCache",
        ]
        for name in caches:
            d = base / name
            d.mkdir(exist_ok=True)
            (d / "data.bin").write_bytes(b"cache")
        for fname in ("rbx-storage.db", "rbx-storage.db-shm",
                      "rbx-storage.db-wal", "rbx-storage.id"):
            (base / fname).write_bytes(b"cache")

        # Залогиненность: LocalStorage + RobloxCookies.dat.
        local_storage = base / "LocalStorage"
        local_storage.mkdir()
        (local_storage / "RobloxCookies.dat").write_bytes(b"encrypted-session-cookie")
        (local_storage / "appStorage.json").write_text('{"user":"x"}', encoding="utf-8")

        # Настройки лаунчера/плеера: ClientSettings и XML в корне.
        cs = base / "ClientSettings"
        cs.mkdir()
        (cs / "ClientAppSettings.json").write_text('{"FFlagTest": true}', encoding="utf-8")
        for name in main.SETTINGS_FILES:
            (base / name).write_text("<Settings/>", encoding="utf-8")
        (base / "ExtraSettings.xml").write_text("<Settings/>", encoding="utf-8")

        # Установка и плагины Studio.
        versions = base / "Versions" / "version-test"
        versions.mkdir(parents=True)
        (versions / "RobloxPlayerBeta.exe").write_bytes(b"exe")
        plugins = base / "Plugins"
        plugins.mkdir()
        (plugins / "MyPlugin.rbxm").write_bytes(b"plugin")

        (self.temp / "Roblox").mkdir()
        (self.temp / "Roblox" / "x.tmp").write_text("x")
        (self.roaming / "Roblox").mkdir()
        (self.roaming / "Roblox" / "y").write_text("y")
        (self.programdata / "Roblox").mkdir()
        (self.programdata / "Roblox" / "z").write_text("z")
        (self.systemroot / "Prefetch" / "ROBLOXPLAYER.EXE-1234.pf").write_text("pf")

        with mock.patch.dict(os.environ, self._env(), clear=False):
            main.cleanup()

        for name in caches:
            self.assertFalse((base / name).exists(), name)
        for fname in ("rbx-storage.db", "rbx-storage.db-shm",
                      "rbx-storage.db-wal", "rbx-storage.id"):
            self.assertFalse((base / fname).exists(), fname)

        self.assertEqual(
            (local_storage / "RobloxCookies.dat").read_bytes(),
            b"encrypted-session-cookie")
        self.assertTrue((local_storage / "appStorage.json").exists())
        self.assertTrue((cs / "ClientAppSettings.json").exists())
        for name in main.SETTINGS_FILES:
            self.assertTrue((base / name).exists(), name)
        self.assertTrue((base / "ExtraSettings.xml").exists())
        self.assertTrue((versions / "RobloxPlayerBeta.exe").exists())
        self.assertTrue((plugins / "MyPlugin.rbxm").exists())

        self.assertFalse((self.temp / "Roblox").exists())
        self.assertTrue((self.roaming / "Roblox" / "y").exists())
        self.assertTrue((self.programdata / "Roblox" / "z").exists())
        self.assertEqual(list((self.systemroot / "Prefetch").glob("*ROBLOX*")), [])

    def test_cleanup_without_roblox_dir_is_safe(self):
        with mock.patch.dict(os.environ, self._env(), clear=False):
            main.cleanup()

    def test_root_junction_cleans_target_keeps_link_and_protected(self):
        target = self.root / "real_roblox"
        target.mkdir()
        (target / "http").mkdir()
        (target / "http" / "data.bin").write_bytes(b"cache")
        (target / "rbx-storage.db").write_bytes(b"cache")
        (target / "LocalStorage").mkdir()
        (target / "LocalStorage" / "RobloxCookies.dat").write_bytes(b"cookie")
        (target / "LocalStorage" / "appStorage.json").write_text("{}", encoding="utf-8")
        (target / "ClientSettings").mkdir()
        (target / "ClientSettings" / "ClientAppSettings.json").write_text("{}", encoding="utf-8")
        (target / "GlobalBasicSettings_13.xml").write_text("<Settings/>", encoding="utf-8")
        (target / "Versions" / "version-x").mkdir(parents=True)
        (target / "Versions" / "version-x" / "RobloxPlayerBeta.exe").write_bytes(b"exe")

        base = self.local / "Roblox"
        _make_junction(base, target)
        self.assertTrue(_is_reparse(base))

        with mock.patch.dict(os.environ, self._env(), clear=False):
            main.cleanup()

        # Ссылка %LOCALAPPDATA%\Roblox на месте, цель не удалена.
        self.assertTrue(_lstat_exists(base))
        self.assertTrue(_is_reparse(base))
        self.assertTrue(target.is_dir())
        self.assertTrue((base / "LocalStorage" / "RobloxCookies.dat").exists())
        self.assertTrue((base / "LocalStorage" / "appStorage.json").exists())
        self.assertTrue((base / "ClientSettings" / "ClientAppSettings.json").exists())
        self.assertTrue((base / "GlobalBasicSettings_13.xml").exists())
        self.assertTrue((base / "Versions" / "version-x" / "RobloxPlayerBeta.exe").exists())
        # Кэш внутри цели вычищен.
        self.assertFalse((target / "http").exists())
        self.assertFalse((target / "rbx-storage.db").exists())

    def test_cache_entry_junction_unlinks_only_and_keeps_target(self):
        outside = self.root / "outside_http"
        outside.mkdir()
        (outside / "keep.bin").write_bytes(b"important")

        base = self.local / "Roblox"
        base.mkdir()
        _make_junction(base / "http", outside)
        (base / "Cache").mkdir()
        (base / "Cache" / "c.bin").write_bytes(b"cache")

        with mock.patch.dict(os.environ, self._env(), clear=False):
            main.cleanup()

        # Ссылка снята, цель не тронута.
        self.assertFalse(_lstat_exists(base / "http"))
        self.assertTrue((outside / "keep.bin").exists())
        self.assertEqual((outside / "keep.bin").read_bytes(), b"important")
        # Обычный кэш удалён.
        self.assertFalse(_lstat_exists(base / "Cache"))

    def test_protected_junction_is_never_touched(self):
        outside_store = self.root / "outside_storage"
        outside_store.mkdir()
        (outside_store / "RobloxCookies.dat").write_bytes(b"cookie")
        outside_cs = self.root / "outside_clientsettings"
        outside_cs.mkdir()
        (outside_cs / "ClientAppSettings.json").write_text("{}", encoding="utf-8")

        base = self.local / "Roblox"
        base.mkdir()
        _make_junction(base / "LocalStorage", outside_store)
        _make_junction(base / "ClientSettings", outside_cs)
        (base / "logs").mkdir()
        (base / "logs" / "log.txt").write_text("x")

        with mock.patch.dict(os.environ, self._env(), clear=False):
            main.cleanup()

        # Защищённые junction-папки не тронуты даже как ссылки.
        self.assertTrue(_lstat_exists(base / "LocalStorage"))
        self.assertTrue(_is_reparse(base / "LocalStorage"))
        self.assertTrue(_lstat_exists(base / "ClientSettings"))
        self.assertTrue(_is_reparse(base / "ClientSettings"))
        self.assertTrue((outside_store / "RobloxCookies.dat").exists())
        self.assertTrue((outside_cs / "ClientAppSettings.json").exists())
        # Обычный кэш удалён.
        self.assertFalse((base / "logs").exists())

    def test_nested_junction_inside_cache_unlinked_not_cleaned(self):
        outside = self.root / "outside_nested"
        outside.mkdir()
        (outside / "keep.bin").write_bytes(b"important")

        base = self.local / "Roblox"
        base.mkdir()
        packages = base / "Packages"
        packages.mkdir()
        (packages / "x.bin").write_bytes(b"cache")
        _make_junction(packages / "nested", outside)

        with mock.patch.dict(os.environ, self._env(), clear=False):
            main.cleanup()

        self.assertFalse(_lstat_exists(base / "Packages"))
        self.assertFalse(_lstat_exists(base / "Packages" / "nested"))
        self.assertTrue((outside / "keep.bin").exists())


class CleanLaunchFindTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="mklink_find_", dir=str(main.PROJECT_ROOT)))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_find_by_prefer_version_dynamic_program_files(self):
        from robloxfix import clean_launch
        pf = self.root / "PF"
        ver = "mklinktestver123"
        exe = pf / "Roblox" / "Versions" / f"version-{ver}" / "RobloxPlayerBeta.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"exe")
        env = {
            "PROGRAMFILES": str(pf),
            "PROGRAMFILES(X86)": str(self.root / "PF86"),
            "LOCALAPPDATA": str(self.root / "LAD"),
        }
        with mock.patch.dict(os.environ, env, clear=False):
            found = clean_launch.find_roblox_exe(prefer_version=ver)
        self.assertEqual(Path(found).resolve(), exe.resolve())

    def test_explicit_exe_wins(self):
        from robloxfix import clean_launch
        exe = self.root / "RobloxPlayerBeta.exe"
        exe.write_bytes(b"exe")
        self.assertEqual(
            Path(clean_launch.find_roblox_exe(explicit=str(exe))).resolve(),
            exe.resolve())


if __name__ == "__main__":
    unittest.main()
