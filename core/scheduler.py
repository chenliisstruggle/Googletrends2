"""共享调度辅助函数。"""
import signal
from datetime import datetime, timedelta

from core.logger import app

running = True


def signal_handler(*_):
    """收到 Ctrl+C 或 SIGTERM 后，让长期循环在安全点退出。"""
    global running
    running = False
    app.info("收到停止信号，将在安全点退出")


def install_signal_handlers():
    """注册进程退出信号处理函数。"""
    signal.signal(signal.SIGINT, signal_handler)
    try:
        signal.signal(signal.SIGTERM, signal_handler)
    except AttributeError:
        pass


def is_running():
    """返回爬虫是否应该继续运行。"""
    return running


def seconds_until_next_hour(now=None, allow_current_hour=True):
    """
    计算距离下一个整点还有多少秒。

    如果 allow_current_hour 为 True，且当前时间正好是 HH:00:00，
    返回 0，让本轮可以立即在整点开始。
    """
    now = now or datetime.now()
    current_hour = now.replace(minute=0, second=0, microsecond=0)
    if allow_current_hour and now == current_hour:
        return 0.0

    target = current_hour + timedelta(hours=1)
    return max(0.0, (target - now).total_seconds())


def next_hour_at(now=None):
    """返回当前时间之后的下一个严格整点。"""
    now = now or datetime.now()
    return now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
