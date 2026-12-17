import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main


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


if __name__ == "__main__":
    unittest.main()
