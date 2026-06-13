"""
导出浏览器登录状态工具

用途：
- 手动登录 Google 后，运行此脚本导出 storage_state
- 导出到 states/stateX.json
- 之后爬虫会自动加载对应状态维持登录

使用方法：
1. 运行脚本（如 python check_login.py --account 1）
2. 在打开的浏览器中登录 Google 账号
3. 按回车键确认，状态会被导出
"""
import argparse
import json
from pathlib import Path

from core.fetcher import init_browser_for_login, close_browser
from core.logger import app

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="导出Google登录状态")
    parser.add_argument("--account", help="账号编号，例如 1；导出到 states/state1.json")
    args = parser.parse_args()

    app.info("开始启动浏览器")

    browser, context, page = init_browser_for_login()
    app.info("浏览器已启动")
    page.goto("https://accounts.google.com", timeout=60000)
    app.info("请在浏览器中完成登录，然后按回车键继续...")
    input("登录完成后按回车键继续...")

    if args.account:
        target = f"states/state{args.account}.json"
    else:
        target = "states/state.json"

    Path(target).parent.mkdir(parents=True, exist_ok=True)
    state = context.storage_state()
    with open(target, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    app.info(f"State导出成功: {target}")

    app.info("关闭浏览器")
    close_browser(browser, context, page)
    app.info(f"完成，State已更新: {target}")
