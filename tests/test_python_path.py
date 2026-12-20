import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Корень проекта — там лежит ensure_python_path.py (запускается до .venv).
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import ensure_python_path as epp  # noqa: E402

_DRIVE = (os.environ.get("SystemDrive") or "X:").rstrip("\\/")
_PATH_A = _DRIVE + r"\A"
_PATH_WIN = _DRIVE + r"\Windows"
_PATH_PY = _DRIVE + r"\Py 312"


class PythonPathHelpersTests(unittest.TestCase):
    def test_is_dir_in_path_handles_case_quotes_slashes(self):
        self.assertTrue(
            epp.is_dir_in_path(f"{_PATH_WIN};{_PATH_PY.lower()}\\;{_PATH_A}", _PATH_PY))
        self.assertTrue(
            epp.is_dir_in_path(f'"{_PATH_PY}";{_PATH_A}', _PATH_PY))
        self.assertFalse(
            epp.is_dir_in_path(f"{_PATH_WIN};{_DRIVE}\\Py312", _PATH_PY))
        self.assertFalse(epp.is_dir_in_path("", _PATH_PY))

    def test_is_dir_in_path_expands_env_vars(self):
        with mock.patch.dict(os.environ, {"PY_TEST_HOME": _PATH_PY}, clear=False):
            self.assertTrue(
                epp.is_dir_in_path(r"%PY_TEST_HOME%\bin", _PATH_PY + r"\bin"))

    def test_build_user_path_preserves_entries_and_adds_once(self):
        old = _PATH_A + r";%USERPROFILE%\bin"
        new, changed = epp.build_user_path_value(old, _PATH_PY)
        self.assertTrue(changed)
        self.assertEqual(new, old + ";" + _PATH_PY)

        new2, changed2 = epp.build_user_path_value(new, _PATH_PY.lower())
        self.assertFalse(changed2)
        self.assertEqual(new2, new)

    def test_build_user_path_empty_and_trailing_semicolon(self):
        py = _DRIVE + r"\Py"
        self.assertEqual(epp.build_user_path_value("", py), (py, True))
        self.assertEqual(epp.build_user_path_value(None, py), (py, True))
        self.assertEqual(
            epp.build_user_path_value(_PATH_A + ";", py),
            (_PATH_A + ";" + py, True))

    def test_resolve_venv_python_returns_base_folder(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            base = root / "base"
            base.mkdir()
            (base / "python.exe").write_bytes(b"x")
            venv = root / "venv"
            (venv / "Scripts").mkdir(parents=True)
            venv_py = venv / "Scripts" / "python.exe"
            venv_py.write_bytes(b"x")
            (venv / "pyvenv.cfg").write_text(f"home = {base}\n", encoding="utf-8")
            self.assertEqual(
                os.path.normcase(epp.resolve_python_folder(str(venv_py))),
                os.path.normcase(str(base)))


class EnsureUserPathTests(unittest.TestCase):
    def test_ok_when_dir_already_in_current_path(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "python.exe"
            fake.write_bytes(b"x")
            with mock.patch.object(epp, "_read_user_path") as read_user, \
                 mock.patch.object(epp, "_write_user_path") as write_user:
                rc, folder, changed = epp.ensure_user_path(
                    str(fake), current_path=d + ";" + _PATH_WIN)
            self.assertEqual(rc, epp.EXIT_OK)
            self.assertEqual(os.path.normcase(folder), os.path.normcase(d))
            self.assertFalse(changed)
            read_user.assert_not_called()
            write_user.assert_not_called()

    def test_adds_dir_to_user_path_and_requests_restart(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "python.exe"
            fake.write_bytes(b"x")
            old = _PATH_A + r";%USERPROFILE%\bin"
            with mock.patch.object(epp, "_read_user_path", return_value=(old, 2)), \
                 mock.patch.object(epp, "_read_machine_path", return_value=_PATH_WIN), \
                 mock.patch.object(epp, "_write_user_path") as write_user, \
                 mock.patch.object(epp, "_notify_environment_change") as notify:
                rc, folder, changed = epp.ensure_user_path(
                    str(fake), current_path=_PATH_WIN)
            self.assertEqual(rc, epp.EXIT_RESTART)
            self.assertEqual(os.path.normcase(folder), os.path.normcase(d))
            self.assertTrue(changed)
            write_user.assert_called_once()
            new_value, value_type = write_user.call_args[0]
            self.assertEqual(new_value, old + ";" + os.path.abspath(d))
            self.assertEqual(value_type, 2)
            notify.assert_called_once()

    def test_registry_has_dir_but_current_path_stale_requests_restart(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "python.exe"
            fake.write_bytes(b"x")
            old = _PATH_A + ";" + d
            with mock.patch.object(epp, "_read_user_path", return_value=(old, 2)), \
                 mock.patch.object(epp, "_read_machine_path", return_value=_PATH_WIN), \
                 mock.patch.object(epp, "_write_user_path") as write_user, \
                 mock.patch.object(epp, "_notify_environment_change") as notify:
                rc, _folder, changed = epp.ensure_user_path(
                    str(fake), current_path=_PATH_WIN)
            self.assertEqual(rc, epp.EXIT_RESTART)
            self.assertFalse(changed)
            write_user.assert_not_called()
            notify.assert_not_called()

    def test_machine_path_has_dir_no_user_path_rewrite(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "python.exe"
            fake.write_bytes(b"x")
            with mock.patch.object(epp, "_read_user_path", return_value=(_PATH_A, 2)), \
                 mock.patch.object(epp, "_read_machine_path", return_value=_PATH_WIN + ";" + d), \
                 mock.patch.object(epp, "_write_user_path") as write_user, \
                 mock.patch.object(epp, "_notify_environment_change") as notify:
                rc, _folder, changed = epp.ensure_user_path(
                    str(fake), current_path=_PATH_WIN)
            self.assertEqual(rc, epp.EXIT_RESTART)
            self.assertFalse(changed)
            write_user.assert_not_called()
            notify.assert_not_called()

    def test_missing_exe_returns_error_without_registry_changes(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(epp, "_write_user_path") as write_user:
                rc, _folder, changed = epp.ensure_user_path(
                    str(Path(d) / "missing" / "python.exe"), current_path="")
            self.assertEqual(rc, epp.EXIT_ERROR)
            self.assertFalse(changed)
            write_user.assert_not_called()


if __name__ == "__main__":
    unittest.main()
