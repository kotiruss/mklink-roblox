import logging
import sys
from datetime import datetime
from pathlib import Path
from ..config import LOGS_DIR

def setup_logger():
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_file = LOGS_DIR / f"RobloxFix_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    
    logger = logging.getLogger("RobloxFix")
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()
    
    fh = logging.FileHandler(log_file, encoding='utf-8')
    fh.setLevel(logging.DEBUG)
    formatter = logging.Formatter('[%(asctime)s] [%(levelname)-5s] %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
    fh.setFormatter(formatter)
    logger.addHandler(fh)
    
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(formatter)
    ch._is_console = True          # метка: этот хендлер пишет в консоль
    logger.addHandler(ch)
    
    return logger


def detach_console_handlers(logger):
    """Убирает консольные хендлеры (нужно перед запуском TUI, иначе логи
    пишутся поверх интерфейса). Файловый хендлер остаётся."""
    for h in logger.handlers[:]:
        if getattr(h, "_is_console", False) or (
                isinstance(h, logging.StreamHandler)
                and not isinstance(h, logging.FileHandler)):
            logger.removeHandler(h)
