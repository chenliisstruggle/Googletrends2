"""
导出浏览器登录 Cookie 工具

用途：
- 手动登录 Google 后，运行此脚本导出 Cookie
- 默认导出到 cookies.json，也可以指定账号导出到 cookies/account_X.json
- 之后爬虫会自动加载对应账号 Cookie 维持登录状态

使用方法：
1. 运行脚本
2. 在打开的浏览器中登录 Google 账号
3. 按回车键确认，Cookie 会被导出
"""
import argparse
from pathlib import Path

from core.fetcher import init_browser_for_login, close_browser, PROFILE_DIR
from core.cookie_manager import export_cookies
from core.logger import app

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="导出 Google 登录 Cookie")
    parser.add_argument("--account", help="账号名，例如 account_1；指定后导出到 cookies/account_1.json")
    parser.add_argument("--cookie-file", help="自定义 Cookie 文件路径；优先级高于 --account")
    args = parser.parse_args()

    app.info("开始启动浏览器")

    # 清空profile目录，确保从头开始登录
    profile_path = Path(PROFILE_DIR)
    # if profile_path.exists():
    #     shutil.rmtree(profile_path)
    #     app.info(f"已清空profile目录: {PROFILE_DIR}")
    # else:
    #     app.info(f"profile目录不存在，将创建新目录")

    browser, context, page = init_browser_for_login()
    app.info("浏览器已启动")

    app.info("正在打开登录页面...")
    page.goto("https://accounts.google.com", timeout=60000)
    app.info("请在浏览器中完成登录，然后按回车键继续...")
    input("登录完成后按回车键继续...")

    if args.cookie_file:
        target_text = args.cookie_file
    elif args.account:
        target_text = f"cookies/{args.account}.json"
    else:
        target_text = "cookies.json"

    app.info(f"开始导出Cookie: {target_text}")
    export_cookies(context, account_name=args.account, cookie_file=args.cookie_file)

    app.info("关闭浏览器")
    close_browser(browser, context, page)
    app.info(f"完成，Cookie已更新: {target_text}")
