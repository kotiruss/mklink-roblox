---
name: windows-junction-safe-cleanup
description: Use when a Windows cleanup, uninstaller, or cache sweep recursively deletes folders that may contain NTFS junctions or symlinks. Inspect every entry with os.lstat, treat only symlinks and directory reparse points as links, unlink the link without touching its target, handle read-only files, retry locked deletions a bounded number of times, filter protected names at the root, and test with real junctions.
---
# Windows Junction-Safe Cleanup

## When to use
- A Windows tool cleans cache, temporary files, or leftover app data and the tree may contain junctions, directory symlinks, or file symlinks.
- A cleanup root or one of its entries is a link to a folder on another drive, so following it would delete unrelated user data.
- Read-only files, locked files, cloud placeholder attributes, or broken links are present.
- You need a small stdlib helper instead of `shutil.rmtree`, with tests proving that link targets survive.

## Why it is universally useful
On Windows, junctions and symlinks look like ordinary folders to `is_dir`, `exists`, `scandir`, and many recursive delete helpers. A cleanup that follows one link can erase a different drive, a backup, or cloud-synced files. Inspecting `lstat` before every operation and unlinking links without entering their targets makes cache cleaners, uninstallers, build cleaners, and disk tools safe on every Windows machine, including developer and OneDrive setups.

## Procedure
1. Do not call `shutil.rmtree` on a tree that may contain links. Implement a small recursive helper that checks each entry with `os.lstat` before acting (reference: `src/robloxfix/core/cleanup_core.py`).
2. Detect existence with `os.lstat`, not `Path.exists()`:
   - `_lstat_exists(p)` calls `os.lstat(str(p))` and returns `True` on success, `False` on `OSError`. A broken symlink still exists to `lstat`.
   - `_is_reparse(p)` examines `os.lstat(str(p))`: return `True` when `stat.S_ISLNK(st.st_mode)`, or when `st.st_mode` is a directory and `st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT` (`0x400`) is set.
   - Do not classify every reparse attribute as a link: cloud placeholder files can carry the attribute while being ordinary files. The reference treats only symlinks and directory reparse points (junctions) as links to unlink.
3. Unlink links without touching their targets:
   - Try `os.rmdir(str(p))` first and `os.unlink(str(p))` second; a junction is removed by `rmdir`, while a file symlink is removed by `unlink`.
   - Never call `chmod`, `scandir`, `iterdir`, or `rmtree` on a detected link. Return success only when `_lstat_exists(p)` is `False` afterwards.
   - For a root that is intentionally a junction, handle it separately: the reference iterates direct children of `%LOCALAPPDATA%\Roblox` and deletes only unprotected entries, leaving the root junction and its protected entries inside the target intact. Passing that root link to the recursive helper would unlink the link itself.
4. Remove ordinary files and directories recursively:
   - For a non-directory, call `os.chmod(str(p), stat.S_IWRITE)` then `unlink`, and verify with `_lstat_exists`. Read-only files fail without clearing the read-only bit.
   - For a directory, enumerate children with `os.scandir(str(p))` into a list first, recursively remove each child, then call `os.rmdir(str(p))`. If `rmdir` fails, try `os.chmod(str(p), stat.S_IWRITE)` and `rmdir` once more. Return success only when the path no longer exists to `lstat`.
   - Check `_is_reparse` before `is_dir`/`scandir` so recursion never descends into a junction target.
5. Bound retries for transient locks (`_safe_rmtree`):
   - If the path is missing return `True`; otherwise try the recursive helper up to 4 times, sleeping 0.4 seconds between attempts (3 sleeps).
   - Log a warning with the path when all attempts fail and return `False`; do not loop forever.
6. Filter protected names at the cleanup root before calling the delete helper:
   - In the reference, `_is_protected_name(name)` lowercases the name and returns `True` for `PROTECTED_DIRS = {"LocalStorage", "ClientSettings", "Versions", "Plugins", "InstalledPlugins"}`, any `.xml` suffix, or any name containing `robloxcookies.dat`.
   - `cleanup()` skips every protected direct entry of `%LOCALAPPDATA%\Roblox` entirely, including a junction or file with a protected name, and only calls the removal helper for unprotected entries. Place protected items at that filtered level and test that they survive.
   - Apply deletion only to known cache locations: the reference cleans `%TEMP%\Roblox`, unprotected direct entries of `%LOCALAPPDATA%\Roblox`, and `%SystemRoot%\Prefetch\*ROBLOX*.pf`; it never deletes `%APPDATA%\Roblox` or `%ProgramData%\Roblox` as whole folders.
7. Provide `dry_run`: in the reference `_remove_or_log` logs `[dry-run] would remove: <path>` and returns without touching disk; only the real mode calls `_safe_rmtree`.
8. Test with real Windows junctions, not only mocks:
   - Create junctions in temporary folders with `_winapi.CreateJunction(str(target), str(link))`.
   - Cover a read-only tree, a root junction whose target is cleaned while the link and protected entries remain, a cache-entry junction where only the link is removed and the target survives, a protected junction that is untouched, a nested junction inside a removable folder whose target survives, and a missing app root that is a no-op.

## Pitfalls
- `Path.exists()` is `False` for broken symlinks; use `lstat` so the link is still unlinked.
- Recursion into a link target through `scandir`/`iterdir`/`is_dir` can erase another drive; check the link bit before any directory call.
- Do not clear read-only or permissions on a link target; only unlink the link itself.
- `os.rmdir` removes directory junctions while `os.unlink` removes file symlinks; trying both in that order covers both without opening the target.
- Cloud placeholders carry reparse attributes but are not links; require symlink mode or directory mode plus reparse attribute.
- Protected-name filtering at the root only protects entries at that level; do not place a protected item under an unprotected parent that will be recursively deleted.
- `%APPDATA%` and `%ProgramData%` app folders can hold settings, not just cache; never wipe them wholesale.
- Retry only a small bounded number of times, and log the final failure instead of spinning.

## Verification
- Reference tests (`tests/test_cleanup.py`, 7 cleanup tests among 9 in the file; junctions created with `_winapi.CreateJunction`): `test_safe_rmtree_removes_readonly_tree`, `test_cleanup_removes_everything_except_login_settings_and_install`, `test_cleanup_without_roblox_dir_is_safe`, `test_root_junction_cleans_target_keeps_link_and_protected`, `test_cache_entry_junction_unlinks_only_and_keeps_target`, `test_protected_junction_is_never_touched`, `test_nested_junction_inside_cache_unlinked_not_cleaned`.
- From the project directory: `.\.venv\Scripts\python.exe -m compileall -q src tests` and `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. Baseline on 2027-01-01: 19 tests OK in 0.193s.
