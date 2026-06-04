"""
谷歌趋势爬虫 - 异步协程版
1 browser + 3 contexts，使用 Playwright async API
支持失败组合在账号间实时移交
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

# 全局共享：失败组合移交队列
# 元素格式: (geo, date, gprop, failed_account_name)
transfer_queue = asyncio.Queue()
# 已认领的组合 {combo_key: 已尝试次数}
claimed_combos = {}
# 保护claimed_combos的锁
claim_lock = asyncio.Lock()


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


async def process_combo(browser, account_name, context, page, geo, date, gprop, logger):
    """
    处理单个组合的抓取逻辑
    失败5次后返回 False，成功返回 True
    """
    total = 3
    for retry in range(total):
        url = build_url(geo, date, gprop)
        raw = await fetch_data_async(context, page, url, logger)
        data = parse(raw) if raw else {}
        if raw and data and (data.get("topSearches") or data.get("risingSearches")):
            #成功：保存数据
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
            return True

        if retry < total - 1:
            logger.info(f"未收到响应({retry+1}/5重试)")
            proxy = await asyncio.to_thread(fetch_proxy)
            logger.info(f"换代理:{proxy['server']}")
            await page.close()
            await context.close()
            context, page = await create_new_context_async(browser, proxy)
            await load_cookies_async(context, account_name, logger=logger)
            await asyncio.sleep(random.uniform(2, 4))

    logger.error(f"5次重试失败:{geo}|{date}|{gprop}")
    return False


async def run_account_async(browser, account_config, combinations):
    """
    单个账号任务（独立循环）
    方案C：失败组合移交给其他账号，空闲时从队列领取任务
    """
    account_name = account_config["name"]
    logger = get_logger(account_name)

    while running:
        proxy = await asyncio.to_thread(fetch_proxy)
        logger.info(f"初始化(代理:{proxy['server']})")

        context, page = await create_new_context_async(browser, proxy)
        await load_cookies_async(context, account_name, logger=logger)

        start_time = time.time()
        own_idx = 0
        success = 0
        failed_count = 0

        # 本轮任务是否全部完成（包括领取的任务）
        all_done = False

        try:
            while running:
                combo = None

                # 1. 优先处理本账号自己的组合
                if own_idx < len(combinations):
                    combo = combinations[own_idx]
                    own_idx += 1
                    geo, date, gprop = combo
                    logger.info(f"[{own_idx}/{len(combinations)}]{geo}|{date}|{gprop}")

                # 2. 本账号任务完成或快完成时，检查队列领取失败任务
                elif not transfer_queue.empty():
                    # 阻塞等待队列中有任务
                    try:
                        failed_combo = await asyncio.wait_for(
                            transfer_queue.get(),
                            timeout=2.0
                        )
                        geo, date, gprop, from_account = failed_combo
                        combo_key = (geo, date, gprop)

                        # 检查是否已达到最大尝试次数
                        async with claim_lock:
                            attempt = claimed_combos.get(combo_key, 0)
                            if attempt >= len(accounts):
                                logger.info(f"组合已尝试{attempt}次，全部失败，放弃: {geo}|{date}|{gprop}")
                                continue
                            claimed_combos[combo_key] = attempt + 1

                        logger.info(f"领取失败任务({from_account}移交，尝试{attempt+1}次): {geo}|{date}|{gprop}")
                        combo = (geo, date, gprop)
                    except asyncio.TimeoutError:
                        # 队列暂时为空，本账号任务也做完了，退出
                        all_done = True
                        break
                else:
                    # 本账号任务完成，队列也空了
                    all_done = True
                    break

                if combo:
                    geo, date, gprop = combo
                    success_flag = await process_combo(
                        browser, account_name, context, page,
                        geo, date, gprop, logger
                    )

                    if success_flag:
                        success += 1
                    else:
                        failed_count += 1
                        # 移交给其他账号
                        await transfer_queue.put((geo, date, gprop, account_name))

                    await asyncio.sleep(random.uniform(3.5, 5.5))

        finally:
            await page.close()
            await context.close()

        elapsed = time.time() - start_time
        logger.info(f"本轮完成: 成功{success}/失败{failed_count}, 耗时{int(elapsed)}秒")

        if all_done or not running:
            # 本轮结束，清空已认领记录，下轮重新开始
            claimed_combos.clear()
            break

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
