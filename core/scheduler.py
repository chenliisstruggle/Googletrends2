"""定时调度"""
import time
import signal
from datetime import datetime
from core.logger import app
from core.fetcher import update_cookies

running = True

def signal_handler(*_):
    global running
    running = False

def run_schedule(func):
    signal.signal(signal.SIGINT, signal_handler)

    now = datetime.now()
    seconds_to_next_hour = (60 - now.minute) * 60 - now.second
    app.info(f"[{now.strftime('%H:%M:%S')}]等待整点({60-now.minute}分{60-now.second}秒)...")
    wait_with_cookie_update(seconds_to_next_hour)

    while running:
        now = datetime.now()
        app.info(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}]开始执行")
        func()
        app.info(f"[{datetime.now().strftime('%H:%M:%S')}]完成,等待下一整点...")

        now = datetime.now()
        seconds_to_next_hour = (60 - now.minute) * 60 - now.second
        wait_with_cookie_update(seconds_to_next_hour)


def wait_with_cookie_update(total_seconds):
    """
    等待期间：
    - 每秒检测 Ctrl+C
    - 每5分钟执行 update_cookie()
    - 精确等待，不累计漂移
    """

    start_time = time.time()
    next_cookie_update = start_time + 300
    end_time = start_time + total_seconds

    while running:
        now = time.time()
        # 到达结束时间
        if now >= end_time:
            break
        # 每5分钟更新一次cookie
        if now >= next_cookie_update:
            try:
                update_cookies()
            except Exception as e:
                app.exception(e)
            # 下一次更新时间
            next_cookie_update += 300
        # 剩余时间不足1秒时精准sleep
        sleep_time = min(1, end_time - now)
        if sleep_time > 0:
            time.sleep(sleep_time)


