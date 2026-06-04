"""日志配置"""
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

DIR = Path(__file__).parent.parent
LOG_DIR = DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

fmt = "%(asctime)s %(message)s"
date_fmt = "%Y-%m-%d %H:%M:%S"

_loggers = {}

def get_logger(account_name):
    if account_name in _loggers:
        return _loggers[account_name]

    logger = logging.getLogger(account_name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.handlers.clear()

    if account_name == "System":
        # 系统日志
        fh = TimedRotatingFileHandler(
            LOG_DIR / "system.log",
            when="midnight", interval=1, backupCount=7, encoding="utf-8",
        )
        fh.setLevel(logging.DEBUG)
    else:
        # 账号日志：每个账号独立文件
        fh = TimedRotatingFileHandler(
            LOG_DIR / f"log_{account_name}.log",
            when="midnight", interval=1, backupCount=7, encoding="utf-8",
        )
        fh.setLevel(logging.INFO)

    fh.setFormatter(logging.Formatter(fmt, datefmt=date_fmt))
    logger.addHandler(fh)

    ch = logging.StreamHandler()
    ch.setLevel(logging.DEBUG)
    ch.setFormatter(logging.Formatter(fmt, datefmt=date_fmt))
    logger.addHandler(ch)

    _loggers[account_name] = logger
    return logger

# 全局日志
app = get_logger("System")