---
name: windows-user-path-without-setx
description: Use when a Windows installer, launcher, or bootstrap script must add a folder (for example the base Python interpreter) to the persistent user PATH. Read and write HKCU\Environment\Path with winreg, preserve existing entries and the REG_SZ/REG_EXPAND_SZ type, avoid setx and HKLM, broadcast WM_SETTINGCHANGE with SendMessageTimeoutW, return distinct status codes, and restart the caller only once.
---
# Windows User PATH Without SETX

## When to use
- A Windows tool starts from a console, `.bat`, or `.cmd` launcher and needs to add its interpreter or tool folder to PATH permanently for the current user.
- `setx` is unsuitable because it can truncate PATH and rewrite its registry type.
- A launcher wants to add a folder once and then restart with the refreshed environment without an infinite restart loop.
- You need a stdlib `winreg` + `ctypes` implementation that works without administrator rights.

## Why it is universally useful
On Windows, an updated PATH in the registry does not reach already-running processes, and `setx` silently truncates PATH and can change its value type. Writing only `HKCU\Environment\Path`, preserving existing entries and type, notifying shells with a bounded broadcast, and returning a restart code gives every Windows installer or launcher a safe, non-admin way to make a tool available in new and restarted terminals.

## Procedure
1. Decide which folder to persist and require that it exists:
   - The reference resolves the Python executable to its base folder (`resolve_python_folder`). For a venv (`Scripts` or `bin` directory next to `pyvenv.cfg`), read the `home` line from `pyvenv.cfg`, check that `home\python.exe` exists, and return that folder; if not, use `sys._base_executable` when it exists, otherwise the executable's own directory.
   - `ensure_user_path` returns `EXIT_ERROR` (`1`) without touching the registry when the resolved folder is empty or `os.path.isdir(folder)` is false.
2. Normalize PATH entries for comparison (`_norm_dir`, `_normalize_entry`, `is_dir_in_path`):
   - Strip whitespace and surrounding double quotes, skip empty entries, expand `%VARIABLE%` with `os.path.expandvars` only for comparison, then apply `os.path.normcase(os.path.normpath(os.path.abspath(entry)))`.
   - Split PATH on `;` and compare normalized entries for exact equality. This handles case, slash direction, quotes, and environment-variable entries.
3. Append the folder without rewriting existing entries (`build_user_path_value`):
   - Use `folder_clean = os.path.abspath(str(folder)).rstrip("\\/")`; if the folder is already in the raw value, return `(raw, False)`.
   - If the current value is empty or whitespace, return `(folder_clean, True)`; if it ends with `;`, append `folder_clean` without another separator; otherwise append `;` plus `folder_clean`.
   - Keep the stored value of existing entries intact (`%VAR%` references are not expanded in the saved value).
4. Read only `HKCU\Environment\Path` as the user value and read HKLM for detection only:
   - `_read_user_path()` opens `HKCU\Environment` with `KEY_READ`, queries value `Path`, and returns `(value, value_type)`; on `OSError` return `(None, winreg.REG_EXPAND_SZ)`.
   - `_read_machine_path()` opens `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment` with `KEY_READ | KEY_WOW64_64KEY`, queries `Path`, and returns `None` on `OSError`.
   - `_write_user_path(value, value_type)` opens or creates `HKCU\Environment` with `CreateKeyEx(..., KEY_READ | KEY_SET_VALUE)`, keeps `REG_SZ` or `REG_EXPAND_SZ` when present, defaults any other type to `REG_EXPAND_SZ`, and calls `winreg.SetValueEx(key, "Path", 0, value_type, value)`. Never write HKLM.
5. Notify the shell about the environment change (`_notify_environment_change`):
   - On Windows call `user32.SendMessageTimeoutW(HWND_BROADCAST=0xFFFF, WM_SETTINGCHANGE=0x001A, 0, "Environment", SMTO_ABORTIFHUNG=0x0002, 5000, byref(result))`; set `argtypes` and `restype` for 64-bit pointer safety.
   - Treat notification as best-effort and swallow exceptions; the registry update is already complete.
6. Return explicit status codes and handle them in the launcher:
   - Constants: `EXIT_OK = 0`, `EXIT_RESTART = 10`, `EXIT_ERROR = 1`. `ensure_user_path` returns `(code, folder, changed)`.
   - If the normalized folder is already in the current process PATH, return `(0, folder, False)` without reading or writing the registry (reference test `test_ok_when_dir_already_in_current_path`).
   - Otherwise read user and machine PATH. If neither contains the folder, append it to user PATH, write the same value type, call the notification, and return `(10, folder, True)`.
   - If the user or machine registry value already contains the folder but the current process PATH is stale, return `(10, folder, False)` without writing or notifying (reference tests `test_registry_has_dir_but_current_path_stale_requests_restart`, `test_machine_path_has_dir_no_user_path_rewrite`).
   - On `OSError`, print a warning and return `(1, folder, False)`.
   - Caller pattern from `Roblox_Clean_Launch.bat`: on exit code 10, if guard variable `ROBLOX_CLEAN_PATH_RESTARTED` is not set, set it to `1`, rebuild PATH from Machine and User registry values, rerun the same script with the same arguments, and propagate its exit code. If the guard is already defined, continue to the main command instead of restarting again.
   - The helper supports `--exe <path>` to check a specific interpreter (`main`).
7. Test without touching the live registry:
   - Use `unittest.mock.patch` on `_read_user_path`, `_read_machine_path`, `_write_user_path`, `_notify_environment_change`, and `os.environ` as the reference tests do.
   - Cover normalization with case, quotes, slashes, and `%VAR%`; append/idempotence/empty/trailing semicolon; venv-to-base resolution; already-in-current-PATH; new user write with type preserved and restart; stale current PATH; folder present in machine PATH; missing folder returning error with no write.

## Pitfalls
- `setx` truncates PATH at 1024 characters and is not a safe way to edit PATH; write the registry value directly.
- Never modify `HKLM` PATH: it needs elevation, affects all users, and may be managed by policy.
- Preserve `REG_SZ` versus `REG_EXPAND_SZ`; default to `REG_EXPAND_SZ` only when the old type is absent or not one of those two.
- Existing PATH entries can contain `%VAR%`; expand them only for comparison, not before saving.
- Do not add a transient venv `Scripts`/`bin` folder to persistent PATH; resolve to the base interpreter folder.
- A registry update never changes the current process environment; the launcher must restart with a freshly rebuilt PATH from Machine + User values.
- Guard the restart with an environment variable and continue on the second pass; otherwise a stale inherited environment causes an endless restart loop.
- Do not use blocking `SendMessage` for `HWND_BROADCAST`; use `SendMessageTimeoutW` with `SMTO_ABORTIFHUNG` and a finite timeout.

## Verification
- Reference tests (`tests/test_python_path.py`, 10 `unittest` tests): `test_is_dir_in_path_handles_case_quotes_slashes`, `test_is_dir_in_path_expands_env_vars`, `test_build_user_path_preserves_entries_and_adds_once`, `test_build_user_path_empty_and_trailing_semicolon`, `test_resolve_venv_python_returns_base_folder`, `test_ok_when_dir_already_in_current_path`, `test_adds_dir_to_user_path_and_requests_restart`, `test_registry_has_dir_but_current_path_stale_requests_restart`, `test_machine_path_has_dir_no_user_path_rewrite`, `test_missing_exe_returns_error_without_registry_changes`.
- From the project directory: `.\.venv\Scripts\python.exe -m compileall -q src tests` and `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. Baseline on 2027-01-01: 19 tests OK in 0.193s (10 in this test file).
