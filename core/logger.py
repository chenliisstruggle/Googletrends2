"""应用日志配置。"""
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

DIR = Path(__file__).parent.parent
LOG_DIR = DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
BACKUP_DAYS = 3

_loggers = {}


def get_logger(account_name):
    """返回总系统日志器，或某个账号独立日志器。"""
    if account_name in _loggers:
        return _loggers[account_name]

    logger = logging.getLogger(account_name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.handlers.clear()

    if account_name == "System":
        file_path = LOG_DIR / "system.log"
        file_level = logging.DEBUG
    else:
        file_path = LOG_DIR / f"log_{account_name}.log"
        file_level = logging.INFO

    file_handler = TimedRotatingFileHandler(
        file_path,
        when="midnight",
        interval=1,
        backupCount=BACKUP_DAYS,
        encoding="utf-8",
    )
    file_handler.setLevel(file_level)
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
    logger.addHandler(console_handler)

    _loggers[account_name] = logger
    return logger


app = get_logger("System")
