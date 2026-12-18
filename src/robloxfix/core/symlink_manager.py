import os
import subprocess
import shutil
import time
from pathlib import Path
from .checks import is_reparse_point

def read_symlink_target(path):
    try:
        target = os.readlink(str(path))
        if target.startswith('\\\\?\\'):
            target = target[4:]
        return Path(target)
    except (OSError, ValueError):
        return None

def normalize_path(p):
    return os.path.normpath(str(p))

class SymlinkManager:
    def __init__(self, logger):
        self.logger = logger

    def verify_symlink(self, src, target):
        if not src.exists() or not is_reparse_point(src):
            return False
        current = read_symlink_target(src)
        return current is not None and normalize_path(current) == normalize_path(target)

    def create_or_update(self, src, target):
        if not target.exists():
            self.logger.error(f"Target {target} does not exist.")
            return False
        if not any(target.iterdir()):
            self.logger.error(f"Target {target} is empty.")
            return False

        # ---- Если src уже является симлинком - обновляем ----
        if src.exists() and is_reparse_point(src):
            current_target = read_symlink_target(src)
            if current_target is not None and normalize_path(current_target) == normalize_path(target):
                self.logger.info(f"[OK] Symlink already points to {target}.")
                return True
            try:
                os.unlink(str(src))
                self.logger.info(f"[OK] Deleted old symlink: {src}")
            except Exception as e:
                self.logger.error(f"Failed to delete old symlink: {e}")
                return False
            cmd = f'mklink /D "{src}" "{target}"'
            self.logger.info(f"Executing: {cmd}")
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            if result.returncode == 0:
                self.logger.info(f"[OK] Updated symlink: {src} -> {target}")
                return self.verify_symlink(src, target)
            self.logger.error(f"Failed to create symlink: {result.stderr}")
            return False

        # ---- Если src существует, но это не симлинк - нужно удалить ----
        if src.exists():
            self.logger.info(f"Deleting existing folder: {src}")
            try:
                # Первая попытка через shutil
                shutil.rmtree(src, ignore_errors=False)
            except Exception as e:
                self.logger.warning(f"First deletion attempt failed: {e}")
                # Вторая попытка через системную команду
                subprocess.run(f'rmdir /s /q "{src}"', shell=True, check=False,
                               capture_output=True, text=True)
            # Проверяем, удалилось ли
            if src.exists():
                self.logger.error(f"Source {src} still exists after deletion. Aborting.")
                return False
            self.logger.info(f"[OK] Deleted folder: {src}")
            # Небольшая задержка для освобождения пути
            time.sleep(0.5)

        # ---- Создаём новый симлинк ----
        cmd = f'mklink /D "{src}" "{target}"'
        self.logger.info(f"Executing: {cmd}")
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        if result.returncode == 0:
            self.logger.info(f"[OK] Created symlink: {src} -> {target}")
            return self.verify_symlink(src, target)
        self.logger.error(f"Failed to create symlink: {result.stderr}")
        return False

    def process_mapping(self, src, target, file_ops, ask_func):
        self.logger.info(f"Processing: {src} -> {target}")
        if not src.exists():
            self.logger.error(f"Source does not exist: {src}")
            return False
        if is_reparse_point(src):
            current = read_symlink_target(src)
            if current is not None and normalize_path(current) == normalize_path(target):
                self.logger.info(f"[OK] Symlink already points to {target}.")
                return True
            self.logger.warning(f"Symlink points to {current}, will update.")
            return self.create_or_update(src, target)
        if not file_ops.copy_with_rollback(src, target, ask_func):
            return False
        return self.create_or_update(src, target)