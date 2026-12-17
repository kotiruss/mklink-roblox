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

    def test_cleanup_removes_safe_cache_and_preserves_login_and_versions(self):
        base = self.local / "Roblox"
        base.mkdir()
        for name in main.CACHE_DIRS:
            d = base / name
            d.mkdir(exist_ok=True)
            (d / "data.bin").write_bytes(b"cache")
        protected = ["LocalStorage", "rbx-storage", "rbx-storage-sc", "logs"]
        for name in protected:
            d = base / name
            d.mkdir(exist_ok=True)
            (d / "session.dat").write_bytes(b"login")
        cookies = base / "LocalStorage" / "RobloxCookies.dat"
        cookies.write_bytes(b"encrypted-session-cookie")
        versions = base / "Versions" / "version-test"
        versions.mkdir(parents=True)
        (versions / "RobloxPlayerBeta.exe").write_bytes(b"exe")
        (self.temp / "Roblox").mkdir()
        (self.temp / "Roblox" / "x.tmp").write_text("x")
        (self.roaming / "Roblox").mkdir()
        (self.roaming / "Roblox" / "y").write_text("y")
        (self.programdata / "Roblox").mkdir()
        (self.programdata / "Roblox" / "z").write_text("z")
        (self.systemroot / "Prefetch" / "ROBLOXPLAYER.EXE-1234.pf").write_text("pf")

        with mock.patch.dict(os.environ, self._env(), clear=False):
            main.cleanup()

        for name in main.CACHE_DIRS:
            self.assertFalse((base / name).exists(), name)
        for name in protected:
            self.assertTrue((base / name / "session.dat").exists(), name)
        self.assertEqual(cookies.read_bytes(), b"encrypted-session-cookie")
        self.assertTrue((versions / "RobloxPlayerBeta.exe").exists())
        self.assertFalse((self.temp / "Roblox").exists())
        self.assertTrue((self.roaming / "Roblox" / "y").exists())
        self.assertTrue((self.programdata / "Roblox" / "z").exists())
        self.assertEqual(list((self.systemroot / "Prefetch").glob("*ROBLOX*")), [])

    def test_cleanup_backs_up_settings_instead_of_deleting(self):
        base = self.local / "Roblox"
        cs = base / "ClientSettings"
        cs.mkdir(parents=True)
        (cs / "ClientAppSettings.json").write_text('{"FFlagTest": true}', encoding="utf-8")
        for name in main.SETTINGS_FILES:
            (base / name).write_text("<Settings/>", encoding="utf-8")

        with mock.patch.dict(os.environ, self._env(), clear=False):
            main.cleanup()

        self.assertFalse((base / "ClientSettings").exists())
        for name in main.SETTINGS_FILES:
            self.assertFalse((base / name).exists())
        backups = list(base.glob("FixBackup_*"))
        self.assertEqual(len(backups), 1)
        self.assertTrue((backups[0] / "ClientSettings" / "ClientAppSettings.json").exists())
        for name in main.SETTINGS_FILES:
            self.assertTrue((backups[0] / name).exists())


if __name__ == "__main__":
    unittest.main()
