import os
import shutil
import time
from pathlib import Path
from .checks import is_reparse_point

# Настройки прогресса
PROGRESS_COPY_INTERVAL = 100      # выводить прогресс каждые N файлов
PROGRESS_DELETE_INTERVAL = 500    # для удаления

class FileOperations:
    def __init__(self, logger):
        self.logger = logger
        self.total_size = 0
        self.copied_size = 0
        self.file_count = 0

    def _get_folder_size(self, path):
        """Подсчёт общего размера папки (для прогресса)."""
        total = 0
        for root, dirs, files in os.walk(str(path)):
            for f in files:
                fp = os.path.join(root, f)
                try:
                    total += os.path.getsize(fp)
                except OSError:
                    pass
        return total

    def _copy_with_progress(self, src, dst, callback=None):
        """
        Рекурсивно копирует src в dst, вызывая callback после каждого файла.
        callback принимает (src_path, dst_path, file_count, copied_bytes, total_bytes).
        """
        total_bytes = self._get_folder_size(src)
        copied_bytes = 0
        file_count = 0
        start_time = time.time()

        def copy_one(src_path, dst_path):
            nonlocal copied_bytes, file_count
            if os.path.isdir(src_path):
                os.makedirs(dst_path, exist_ok=True)
                return
            # Копируем файл
            try:
                shutil.copy2(src_path, dst_path)
                size = os.path.getsize(src_path)
                copied_bytes += size
                file_count += 1
                if callback:
                    callback(src_path, dst_path, file_count, copied_bytes, total_bytes)
            except Exception as e:
                self.logger.error(f"Failed to copy {src_path}: {e}")
                raise

        # Обходим исходную папку
        for root, dirs, files in os.walk(str(src)):
            rel_path = os.path.relpath(root, str(src))
            if rel_path == '.':
                rel_path = ''
            dest_dir = os.path.join(str(dst), rel_path)
            os.makedirs(dest_dir, exist_ok=True)
            for f in files:
                src_file = os.path.join(root, f)
                dst_file = os.path.join(dest_dir, f)
                copy_one(src_file, dst_file)

        elapsed = time.time() - start_time
        return file_count, copied_bytes, elapsed

    def copy_with_rollback(self, src, dst, ask_func):
        """Копирует src в dst с прогрессом и откатом при ошибке."""
        if not src.exists():
            self.logger.error(f"Source folder does not exist: {src}")
            return False
        if is_reparse_point(src):
            self.logger.warning("Source is a symlink. Copy skipped.")
            return True

        if dst.exists():
            self.logger.warning(f"Target folder already exists: {dst}")
            if ask_func(f"Delete {dst} and all its contents before copying?"):
                # Удаляем с прогрессом
                self._delete_with_progress(dst)
            else:
                self.logger.warning("Operation cancelled by user.")
                return False

        self.logger.info(f"Copying {src} -> {dst} ... (this may take a while)")
        try:
            # Прогресс-колбэк
            def progress_cb(src_path, dst_path, file_count, copied_bytes, total_bytes):
                if file_count % PROGRESS_COPY_INTERVAL == 0:
                    pct = (copied_bytes / total_bytes * 100) if total_bytes > 0 else 0
                    mb = copied_bytes / (1024*1024)
                    self.logger.info(f"  Progress: {file_count} files, {mb:.1f} MB ({pct:.1f}%)")

            file_count, copied_bytes, elapsed = self._copy_with_progress(src, dst, progress_cb)
            mb = copied_bytes / (1024*1024)
            self.logger.info(f"[OK] Copied {file_count} files, {mb:.1f} MB in {elapsed:.1f} sec.")
            return True
        except Exception as e:
            self.logger.error(f"Copy error: {e}")
            if dst.exists():
                self.logger.info("Rolling back (deleting partially copied folder)...")
                shutil.rmtree(dst, ignore_errors=True)
                self.logger.info("[OK] Rollback performed.")
            return False

    def _delete_with_progress(self, path):
        """Удаляет папку с выводом прогресса каждые N файлов."""
        self.logger.info(f"Deleting {path} ...")
        file_count = 0
        start_time = time.time()
        try:
            for root, dirs, files in os.walk(str(path), topdown=False):
                for f in files:
                    try:
                        os.remove(os.path.join(root, f))
                        file_count += 1
                        if file_count % PROGRESS_DELETE_INTERVAL == 0:
                            self.logger.info(f"  Deleted {file_count} files so far...")
                    except OSError:
                        pass
                for d in dirs:
                    try:
                        os.rmdir(os.path.join(root, d))
                    except OSError:
                        pass
            # Удаляем корневую папку
            shutil.rmtree(path, ignore_errors=True)
            elapsed = time.time() - start_time
            self.logger.info(f"[OK] Deleted {file_count} files in {elapsed:.1f} sec.")
        except Exception as e:
            self.logger.error(f"Delete error: {e}")