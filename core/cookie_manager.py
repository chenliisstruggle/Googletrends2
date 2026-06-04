"""
Cookie 管理模块
功能：
- 从 cookies.json 加载登录态 cookie 到 Playwright 浏览器
- 将浏览器 cookie 导出到 cookies.json 持久化
- 修正 sameSite 属性以兼容 Playwright
说明：
- cookies.json 由 check_login.py 工具导出
- 加载 cookie 后可维持 Google 账号登录状态，避免每次重新验证
"""

import json
from pathlib import Path
from core.logger import app

COOKIES_FILE = "cookies.json"  # 默认cookie文件路径


def load_cookies(context, account_name=None, cookie_file=None, logger=None):
    """
    从cookies.json加载cookie到浏览器上下文

    Args:
        context: Playwright 浏览器上下文
        account_name: 账号名（如 "account_1"），用于构建 cookies/account_X.json 路径
        cookie_file: cookie 文件路径，默认使用 COOKIES_FILE
        logger: 日志记录器，默认使用 app

    Returns:
        bool: 加载是否成功
    """
    if logger is None:
        from core.logger import app as logger
    if cookie_file is None:
        if account_name:
            cookie_file = f"cookies/{account_name}.json"
        else:
            cookie_file = COOKIES_FILE
    cookie_path = Path(cookie_file)
    if cookie_path.exists():
        try:
            with open(cookie_file, "r", encoding="utf-8") as f:
                cookies = json.load(f)
            # 修正 Playwright 不接受的 sameSite 值
            valid_samesite = {"Strict", "Lax", "None"}
            for c in cookies:
                samesite = c.get("sameSite")
                if samesite not in valid_samesite:
                    c["sameSite"] = "None"
            context.add_cookies(cookies)
            logger.info(f"已从{cookie_file}加载{len(cookies)}个cookie")
            return True
        except Exception as e:
            logger.error(f"加载cookie失败:{e}")
    return False


def export_cookies(context, account_name=None, cookie_file=None, logger=None):
    """
    从浏览器上下文导出 cookie 到 cookies.json

    Args:
        context: Playwright 浏览器上下文
        account_name: 账号名（如 "account_1"），用于构建 cookies/account_X.json 路径
        cookie_file: cookie 文件路径，默认使用 COOKIES_FILE
        logger: 日志记录器，默认使用 app

    Returns:
        bool: 导出是否成功
    """
    if logger is None:
        from core.logger import app as logger
    if cookie_file is None:
        if account_name:
            cookie_file = f"cookies/{account_name}.json"
        else:
            cookie_file = COOKIES_FILE
    cookies = context.cookies()
    if cookies:
        with open(cookie_file, "w", encoding="utf-8") as f:
            json.dump(cookies, f, indent=2, ensure_ascii=False)
        logger.info(f"已导出{len(cookies)}个cookie到{cookie_file}")
        return True
    else:
        logger.info("没有 cookie 可导出")
        return False
