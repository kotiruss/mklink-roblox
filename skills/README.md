# Project skills

Read this file before a task to choose the relevant skill. Each skill here was extracted from verified code and tests in this project; open the skill file when its trigger matches.

- `windows-junction-safe-cleanup.md` — apply when a Windows cleanup, uninstaller, or cache sweep recursively deletes folders that may contain junctions or symlinks; inspect with `lstat`, unlink links without touching targets, handle read-only files, retry bounded times, filter protected root entries, and test with real junctions. Useful for almost every Windows cleanup tool and disk utility.
- `windows-user-path-without-setx.md` — apply when a Windows installer or launcher adds a folder to the persistent user PATH; write only `HKCU\Environment\Path`, preserve entries and `REG_SZ`/`REG_EXPAND_SZ`, avoid `setx` and HKLM, notify with `SendMessageTimeoutW`, and restart once with a guard. Useful for almost every Windows installer, bootstrap script, and launcher.

When you add, update or remove a skill in this folder, add or update a short note here stating when the agent must apply it.
