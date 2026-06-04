"""
谷歌趋势爬虫 - 异步协程版
1 browser + 3 contexts，使用 Playwright async API
"""
import asyncio
import json
import random
import time
from datetime import datetime
from pathlib import Path
from itertools import product

from config.settings import countries, dates, gprops, accounts
from core.fetcher import build_url, launch_browser_async, create_new_context_async, load_cookies_async, cookie_update_loop
from core.proxy_manager import fetch_proxy
from core.parser import parse
from core.scheduler import signal_handler, running
from core.logger import get_logger, app
from reporter.formatter import parse_to_standard
from reporter.uploader import upload_data

DIR = Path(__file__).parent
RESULTS_DIR = DIR / "results"
FORMATTED_DIR = DIR / "formatted"


def distribute_combinations():
    """轮转分配组合到 N 个账号"""
    all_combinations = list(product(countries, dates, gprops))
    account_queues = {acc["name"]: [] for acc in accounts}
    num_accounts = len(accounts)
    for i, combo in enumerate(all_combinations):
        account_name = accounts[i % num_accounts]["name"]
        account_queues[account_name].append(combo)
    return account_queues


async def fetch_data_async(context, page, url, logger):
    """异步抓取页面数据"""
    from core.fetcher import fetch_with_page_async
    return await fetch_with_page_async(context, page, url, logger=logger)


async def run_account_async(browser, account_config, combinations):
    """单个账号任务（独立循环）"""
    account_name = account_config["name"]
    logger = get_logger(account_name)

    while running:
        proxy = await asyncio.to_thread(fetch_proxy)
        logger.info(f"初始化(代理:{proxy['server']})")

        context, page = await create_new_context_async(browser, proxy)
        await load_cookies_async(context, account_name, logger=logger)

        total = len(combinations)
        success = 0
        records_count = 0
        start_time = time.time()

        try:
            for i, (geo, date, gprop) in enumerate(combinations, 1):
                logger.info(f"[{i}/{total}]{geo}|{date}|{gprop}")

                for retry in range(5):
                    url = build_url(geo, date, gprop)
                    raw = await fetch_data_async(context, page, url, logger)
                    data = parse(raw) if raw else {}
                    if raw and data and (data.get("topSearches") or data.get("risingSearches")):
                        break
                    if retry < 4:
                        logger.info(f"未收到响应({retry+1}/5重试)")
                        proxy = await asyncio.to_thread(fetch_proxy)
                        logger.info(f"换代理:{proxy['server']}")
                        await page.close()
                        await context.close()
                        context, page = await create_new_context_async(browser, proxy)
                        await load_cookies_async(context, account_name, logger=logger)
                        await asyncio.sleep(random.uniform(2, 4))
                else:
                    logger.error(f"5次重试失败")
                    continue

                ts = datetime.now().strftime("%Y%m%d%H%M%S")
                suffix = f"{geo}_{date.replace(' ', '')}_{gprop}_{ts}"
                out_file = RESULTS_DIR / f"{suffix}.json"
                with open(out_file, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)

                records = parse_to_standard(data, geo, date, gprop)
                formatted_file = FORMATTED_DIR / f"{suffix}.json"
                with open(formatted_file, "w", encoding="utf-8") as f:
                    json.dump(records, f, ensure_ascii=False, indent=2)

                upload_data(records, logger)
                success += 1
                records_count += len(records)
                await asyncio.sleep(random.uniform(5, 7))

        finally:
            await page.close()
            await context.close()

        elapsed = time.time() - start_time
        logger.info(f"完成{success}/{total},耗时{int(elapsed)}秒")

        # 计算距离下一个整点的时间，等待期间每5分钟更新cookie
        now = datetime.now()
        seconds_to_next_hour = (60 - now.minute) * 60 - now.second
        logger.info(f"等待下一整点({seconds_to_next_hour}秒)...")
        await cookie_update_loop(browser, account_name, logger, seconds_to_next_hour)


async def run_all_async():
    """1 browser + N 账号协程并发（无限循环）"""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    FORMATTED_DIR.mkdir(parents=True, exist_ok=True)

    account_combinations = distribute_combinations()
    total_combos = sum(len(c) for c in account_combinations.values())

    app.info(f"开始执行({total_combos}组合/{len(accounts)}账号并发)")

    browser = await launch_browser_async()
    try:
        # 启动 N 个账号任务（无限循环），共享同一个 browser
        tasks = [asyncio.create_task(run_account_async(browser, acc, account_combinations[acc["name"]])) for acc in accounts]
        await asyncio.gather(*tasks)
    finally:
        await browser.close()


def run_schedule_async(func):
    """异步调度（直接启动，不等待整点）"""
    import signal as sig
    sig.signal(sig.SIGINT, signal_handler)
    asyncio.run(func())  # run_all_async 本身会等待整点和更新cookie


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="谷歌趋势爬虫（异步协程版）")
    parser.add_argument("--schedule", action="store_true", help="定时模式")
    parser.add_argument("--now", action="store_true", help="立即运行一次")
    args = parser.parse_args()

    if args.schedule:
        app.info("[调度模式]")
        if args.now:
            asyncio.run(run_all_async())
        run_schedule_async(run_all_async)
    else:
        asyncio.run(run_all_async())
