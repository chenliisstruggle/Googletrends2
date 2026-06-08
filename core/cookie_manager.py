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

COOKIES_FILE = "cookies.json"  # 默认 Cookie 文件路径


def load_cookies(context, account_name=None, cookie_file=None, logger=None):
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
            logger.info(f"Cookie加载成功: {cookie_file} ({len(cookies)}条)")
            return True
        except Exception as e:
            logger.error(f"Cookie加载失败: {type(e).__name__}: {e}")
    return False


def export_cookies(context, account_name=None, cookie_file=None, logger=None):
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
        logger.info(f"Cookie导出成功: {cookie_file} ({len(cookies)}条)")
        return True
    else:
        logger.info("没有可导出的Cookie")
        return False
