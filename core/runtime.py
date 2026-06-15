"""Google Trends 抓取运行主逻辑。"""
import asyncio
import json
import random
import time
from datetime import datetime
from itertools import product
from pathlib import Path

from config.settings import accounts, countries, dates, gprops
from config.settings import proxy as fallback_proxy
from core import scheduler
from core.fetcher import (
    AccountLoggedOutError,
    build_url,
    create_new_context_async,
    fetch_with_page_async,
    launch_browser_async,
    refresh_account_cookies_async,
)
from core.logger import app, get_logger
from core.parser import parse
from core.proxy_manager import fetch_proxy
from core.retry_queue import FailedRetryQueue, RetryItem
from core.stats import AccountRoundStats, SystemRoundStats, log_account_round_stats
from reporter.formatter import parse_to_standard

DIR = Path(__file__).parent.parent
RESULTS_DIR = DIR / "results"
FORMATTED_DIR = DIR / "formatted"

INTERNAL_RETRIES_PER_ACCOUNT = 3
#单个账号对同一个任务的最大重试次数。失败后换代理重试，3次都失败才移交给其它账号
COOKIE_REFRESH_INTERVAL_SECONDS = 86400  # 不更新state（24hour）
#等待整点期间，每600秒（10分钟）刷新一次State，保持登录态不过期
STOP_REFRESH_BEFORE_HOUR_SECONDS = 600
#整点前600秒（10分钟）停止刷新 State，避免刷新操作影响整点抓取的启动
CONTEXT_CLOSE_TIMEOUT_SECONDS = 15
#关闭浏览器Context/Page时的超时时间（秒）。防止关闭卡住导致程序阻塞


class AccountSession:
    """单个账号的短生命周期 Context 管理器。"""

    def __init__(self, account_config):
        self.browser = None
        self.config = account_config
        self.name = account_config["name"]
        self.logger = get_logger(self.name)
        self.context = None
        self.page = None
        self.proxy = None
        self.online = False
        self.disabled = False
        self.disabled_reason = None

    async def start(self):
        """标记账号可用；Context 在抓取或 State 更新开始时再创建。"""
        if self.disabled:
            return False
        if self.browser is None:
            self.browser = await launch_browser_async()
        self.online = True
        return True

    async def ensure_ready(self):
        """确认账号是否可参与本轮任务。"""
        if self.disabled:
            return False
        if self.online:
            return True
        return await self.start()

    async def rebuild_context(self, reason):
        """先关闭旧 Page/Context，再换代理重建并加载账号 State。"""
        await self.close_context()
        if self.browser is None:
            self.browser = await launch_browser_async()

        self.proxy = await asyncio.to_thread(fetch_proxy)
        if not self.proxy:
            self.proxy = fallback_proxy
            self.logger.warning("代理接口失败，使用配置兜底代理")

        proxy_text = self.proxy.get("server") if self.proxy else "无代理"
        self.logger.info(f"{reason}: {proxy_text}")

        state_path = self.config.get("state")
        context, page = await create_new_context_async(self.browser, self.proxy, storage_state=state_path)

        self.context = context
        self.page = page
        self.online = True

    async def refresh_cookies(self):
        """每次独立创建 Context 更新 State，结束后关闭 Page/Context。"""
        if not await self.ensure_ready():
            return False

        try:
            state_path = self.config.get("state")
            await self.rebuild_context("State更新开始")
            if await refresh_account_cookies_async(self.context, self.page, self.name, self.logger, state_path=state_path):
                return True

            self.logger.warning("State更新失败，换代理重试")
            await self.rebuild_context("State更新换代理")
            if await refresh_account_cookies_async(self.context, self.page, self.name, self.logger, state_path=state_path):
                return True

            self.logger.error("State更新失败")
            return False
        except AccountLoggedOutError as exc:
            await self.mark_login_lost(exc.scene)
            return False
        except Exception as exc:
            self.logger.error(f"State更新异常: {type(exc).__name__}: {exc}")
            return False
        finally:
            await self.close_context()

    async def close_context(self):
        """阶段结束时关闭当前 Page/Context，但账号仍保持在线。"""
        await self._close_pair(self.context, self.page)
        self.context = None
        self.page = None

    async def close(self):
        """程序退出时关闭本账号 Page/Context。"""
        await self.close_context()
        if self.browser:
            try:
                await self.browser.close()
            except Exception as exc:
                self.logger.warning(f"关闭账号Browser失败，已忽略: {type(exc).__name__}: {exc}")
            finally:
                self.browser = None
        self.online = False

    async def mark_login_lost(self, scene):
        if not self.disabled:
            if scene == "cookie_update":
                self.logger.error(f"账号已掉登录，停止本账号后续State更新：{self.name}")
            else:
                self.logger.error(f"账号已掉登录，停止本账号后续抓取：{self.name}")
        self.disabled = True
        self.disabled_reason = "login_lost"
        self.online = False
        await self.close_context()

    async def _close_pair(self, context, page):
        try:
            if page and not page.is_closed():
                await asyncio.wait_for(page.close(), timeout=CONTEXT_CLOSE_TIMEOUT_SECONDS)
        except Exception as exc:
            self.logger.warning(f"关闭旧页面失败，已忽略: {type(exc).__name__}: {exc}")
        try:
            if context:
                await asyncio.wait_for(context.close(), timeout=CONTEXT_CLOSE_TIMEOUT_SECONDS)
        except Exception as exc:
            self.logger.warning(f"关闭旧Context失败，已忽略: {type(exc).__name__}: {exc}")


def all_combinations():
    """返回配置里的全部Google Trends组合"""
    return list(product(countries, dates, gprops))


def distribute_combinations(active_sessions, combinations):
    """把组合尽量平均分配给所有在线账号。"""
    queues = {session.name: [] for session in active_sessions}
    if not active_sessions:
        return queues

    for idx, combo in enumerate(combinations):
        session = active_sessions[idx % len(active_sessions)]
        queues[session.name].append(combo)
    return queues


def can_refresh_cookies(remaining_seconds):
    """判断距离下个整点前是否还允许启动 State 更新。"""
    return remaining_seconds >= STOP_REFRESH_BEFORE_HOUR_SECONDS


def resolve_run_mode(schedule=False, now=False):
    """根据命令行参数决定是否启动即跑、是否跑完一轮退出。"""
    run_immediately = now
    run_once = now and not schedule
    return run_immediately, run_once


async def fetch_data_async(session, url):
    """用账号复用页面调用现有fXqlme抓取逻辑。"""
    state_path = session.config.get("state")
    return await fetch_with_page_async(
        session.context,
        session.page,
        url,
        logger=session.logger,
        account_name=session.name,
        state_path=state_path,
    )


async def process_combo(session, combo, account_stats):
    """抓取、解析、保存并处理一个配置组合。"""
    geo, date, gprop = combo
    account_stats.processed += 1
    url = build_url(geo, date, gprop)

    for attempt in range(1, INTERNAL_RETRIES_PER_ACCOUNT + 1):
        try:
            raw = await fetch_data_async(session, url)
            data = parse(raw) if raw else None
        except AccountLoggedOutError:
            raise
        except Exception as exc:
            raw = None
            data = None
            session.logger.error(f"抓取或解析异常: {type(exc).__name__}: {exc}")
        
        if raw and data and (data.get("topSearches") or data.get("risingSearches")):
            try:
                record_count = await save_and_upload(combo, data, session.logger)
                account_stats.success += 1
                session.logger.info(f"抓取成功:{geo}|{date}|{gprop}({record_count}条)")
                return True
            except Exception as exc:
                session.logger.error(f"保存异常:{type(exc).__name__}: {exc}")

        if attempt < INTERNAL_RETRIES_PER_ACCOUNT:
            session.logger.warning(
                f"换代理重试 ({attempt + 1}/{INTERNAL_RETRIES_PER_ACCOUNT}): {geo}|{date}|{gprop}"
            )
            await session.rebuild_context("换代理重建Context")
            await asyncio.sleep(random.uniform(1.5, 3.0))

    account_stats.failed += 1
    session.logger.error(
        f"{geo}|{date}|{gprop}换代理{INTERNAL_RETRIES_PER_ACCOUNT}次仍未抓到数据"
    )
    return False


async def save_and_upload(combo, data, logger):
    """保存原始数据和标准化数据；测试阶段先跳过接口上报。"""
    geo, date, gprop = combo
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    suffix = f"{geo}_{date.replace(' ', '')}_{gprop}_{ts}"

    raw_file = RESULTS_DIR / f"{suffix}.json"
    formatted_file = FORMATTED_DIR / f"{suffix}.json"

    with raw_file.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    records = parse_to_standard(data, geo, date, gprop)
    with formatted_file.open("w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

    # from reporter.uploader import upload_data
    # upload_ok, _ = await asyncio.to_thread(upload_data, records, logger)
    # if upload_ok:
    #     logger.info(f"上报成功:{geo}|{date}|{gprop}({len(records)}条)")
    # else:
    #     logger.warning(f"上报失败或无数据:{geo}|{date}|{gprop}")
    return len(records)


async def run_primary_tasks(session, combinations, stats, system_stats, retry_enabled, retry_queue):
    """执行本账号自己的任务，失败后放入共享重试队列。"""
    total = len(combinations)

    for idx, combo in enumerate(combinations, 1):
        if not scheduler.is_running():
            break
        if getattr(session, "disabled", False) or not getattr(session, "online", True):
            break

        geo, date, gprop = combo
        session.logger.info(f"[{idx}/{total}] {geo}|{date}|{gprop}")
        stop_after_current = False
        try:
            ok = await process_combo(session, combo, stats)
        except AccountLoggedOutError as exc:
            ok = False
            stop_after_current = True
            stats.failed += 1
            if hasattr(session, "mark_login_lost"):
                await session.mark_login_lost(exc.scene)

        if ok:
            system_stats.final_success.add(combo)
        elif retry_enabled:
            await retry_queue.put(RetryItem(combo=combo, from_account=session.name))
            stats.handed_off += 1
            system_stats.handoff_retry += 1
            session.logger.warning(f"移交失败任务:{geo}|{date}|{gprop}")
        else:
            system_stats.final_failed.add(combo)
            session.logger.error(f"单账号最终失败:{geo}|{date}|{gprop}")

        if stop_after_current:
            remaining = combinations[idx:]
            if remaining:
                if retry_enabled:
                    for remaining_combo in remaining:
                        await retry_queue.put(RetryItem(combo=remaining_combo, from_account=session.name))
                    stats.handed_off += len(remaining)
                    system_stats.handoff_retry += len(remaining)
                    session.logger.warning(f"账号下线，剩余任务已移交:{len(remaining)}")
                else:
                    system_stats.final_failed.update(remaining)
                    session.logger.error(f"账号下线，剩余任务最终失败:{len(remaining)}")
            break

        await asyncio.sleep(random.uniform(2.2, 3.8))


async def run_retry_from_queue(session, retry_queue, all_primary_done, stats, system_stats):
    """本账号任务完成后，接手其它账号的失败组合重试一次。"""
    while scheduler.is_running():
        if getattr(session, "disabled", False) or not getattr(session, "online", True):
            return

        item = await retry_queue.get_for(session.name)
        if item is None:
            if all_primary_done.is_set():
                return
            await asyncio.sleep(0.5)
            continue

        geo, date, gprop = item.combo
        stats.retry_received += 1
        session.logger.info(f"接手重试:{geo}|{date}|{gprop} 来源={item.from_account}")
        try:
            ok = await process_combo(session, item.combo, stats)
        except AccountLoggedOutError as exc:
            ok = False
            if hasattr(session, "mark_login_lost"):
                await session.mark_login_lost(exc.scene)
        except Exception as exc:
            ok = False
            session.logger.error(f"重试异常: {type(exc).__name__}: {exc}")

        if ok:
            stats.retry_success += 1
            system_stats.retry_success += 1
            system_stats.final_success.add(item.combo)
            session.logger.info(f"重试成功: {geo}|{date}|{gprop}")
        else:
            stats.retry_failed += 1
            system_stats.retry_failed += 1
            system_stats.final_failed.add(item.combo)
            session.logger.error(f"重试后最终失败: {geo}|{date}|{gprop}")
        await asyncio.sleep(random.uniform(1.5, 3.0))


async def run_round(sessions):
    """执行一轮全局整点抓取。"""
    combinations = all_combinations()
    active_sessions = []
    for session in sessions:
        if await session.ensure_ready():
            active_sessions.append(session)

    system_stats = SystemRoundStats(total_combos=len(combinations))
    #定义的数据类，用于统计一轮抓取的全局结果
    if not active_sessions:
        app.error("没有可用账号，本轮跳过")
        system_stats.final_failed.update(combinations)
        return system_stats, []

    account_queues = distribute_combinations(active_sessions, combinations)
    stats_by_account = {
        session.name: AccountRoundStats(session.name)
        for session in active_sessions
    }
    retry_enabled = len(active_sessions) > 1
    #是否启用跨账号重试机制；只有当在线账号数>1时才启用（比如2个账号互相接手对方的失败任务）。如果只有1个账号，重试没意义，直接标记失败。
    retry_queue = FailedRetryQueue()
    #创建一个跨账号共享的失败任务队列。当某个账号抓取失败时，把任务扔进这个队列，等待其它账号取走重试。FailedRetryQueue是线程安全的异步队列
    all_primary_done = asyncio.Event()
    '''
    一个信号事件，用于标记"所有账号的第一轮任务是否已完成"。初始为unset状态，当done_count>=len(active_sessions) 时set。它用来通知重试worker："主任务全跑完了，可以来取队列里的失败任务了"。
    '''
    done_count = 0
    done_lock = asyncio.Lock()

    async def mark_primary_done():
        nonlocal done_count
        async with done_lock:
            done_count += 1
            if done_count >= len(active_sessions):
                all_primary_done.set()

    async def run_account_worker(session):
        stats = stats_by_account[session.name]
        try:
            if hasattr(session, "rebuild_context"):
                await session.rebuild_context("抓取开始")

            try:
                await run_primary_tasks(
                    session,
                    account_queues[session.name],
                    stats,
                    system_stats,
                    retry_enabled,
                    retry_queue,
                )
            finally:
                await mark_primary_done()

            if retry_enabled and not getattr(session, "disabled", False):
                await run_retry_from_queue(
                    session,
                    retry_queue,
                    all_primary_done,
                    stats,
                    system_stats,
                )
        finally:
            if hasattr(session, "close_context"):
                await session.close_context()

    allocation_text = ", ".join(
        f"{session.name}:{len(account_queues[session.name])}"
        for session in active_sessions
    )
    app.info(
        f"整点抓取开始: 组合={len(combinations)}, 账号={len(active_sessions)}, 分配={allocation_text}"
    )

    start_time = time.time()
    account_tasks = [
        asyncio.create_task(run_account_worker(session))
        for session in active_sessions
    ]
    account_results = await asyncio.gather(*account_tasks, return_exceptions=True)

    for result in account_results:
        if isinstance(result, Exception):
            app.error(f"账号任务异常:{type(result).__name__}: {result}")

    for item in await retry_queue.remaining():
        system_stats.final_failed.add(item.combo)
        system_stats.retry_failed += 1
        geo, date, gprop = item.combo
        app.error(f"未被其它账号重试，最终失败:{geo}|{date}|{gprop}")

    for session in active_sessions:
        log_account_round_stats(session, stats_by_account[session.name])

    elapsed = int(time.time() - start_time)
    final_success = len(system_stats.final_success)
    final_failed = len(system_stats.final_failed)
    app.info(
        "本轮全部抓取结束: "
        f"耗时={elapsed}秒, 成功={final_success}, 失败={final_failed}"
    )
    if system_stats.final_failed:
        app.error("本轮失败组合:")
        for idx, combo in enumerate(sorted(system_stats.final_failed), 1):
            geo, date, gprop = combo
            app.error(f"{idx}. {geo}|{date}|{gprop}")
    return system_stats, list(stats_by_account.values())


async def wait_until_hour_for_first_round():
    """等待到整点，确保第一轮抓取从整点开始。"""
    seconds = scheduler.seconds_until_next_hour(allow_current_hour=True)
    if seconds <= 0:
        app.info("当前已到整点，立即开始抓取")
        return

    target = scheduler.next_hour_at()
    app.info(f"等待整点启动: 目标={target:%Y-%m-%d %H:%M:%S}, 剩余={int(seconds)}秒")
    await sleep_until(target)


async def wait_with_cookie_refresh(sessions):
    """等待下一整点，并按配置间隔更新 State。"""
    end_at = scheduler.next_hour_at()
    next_refresh_at = datetime.now().timestamp() + COOKIE_REFRESH_INTERVAL_SECONDS
    app.info(f"等待下一整点: 目标={end_at:%Y-%m-%d %H:%M:%S}")

    while scheduler.is_running():
        now = datetime.now()
        remaining = (end_at - now).total_seconds()
        if remaining <= 0:
            break

        if not can_refresh_cookies(remaining):
            await asyncio.sleep(min(1.0, remaining))
            continue

        now_ts = time.time()
        if now_ts >= next_refresh_at:
            results = await asyncio.gather(
                *(session.refresh_cookies() for session in sessions if session.online),
                return_exceptions=True,
            )
            ok_count = sum(1 for result in results if result is True)
            fail_count = len(results) - ok_count
            app.info(f"等待阶段State更新结束: 成功={ok_count}, 失败={fail_count}")
            next_refresh_at += COOKIE_REFRESH_INTERVAL_SECONDS
            continue

        sleep_seconds = min(1.0, remaining, max(0.1, next_refresh_at - now_ts))
        await asyncio.sleep(sleep_seconds)


async def sleep_until(target):
    """低 CPU 占用地精确等待，同时检查退出信号。"""
    while scheduler.is_running():
        remaining = (target - datetime.now()).total_seconds()
        if remaining <= 0:
            return
        await asyncio.sleep(min(1.0, remaining))


async def run_all_async(run_once=False, run_immediately=False):
    
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    FORMATTED_DIR.mkdir(parents=True, exist_ok=True)
    scheduler.install_signal_handlers()

    app.info("程序启动")
    sessions = [AccountSession(account) for account in accounts]

    try:
        init_results = await asyncio.gather(
            *(session.start() for session in sessions),
            return_exceptions=True,
        )
        online_count = sum(1 for result in init_results if result is True)
        app.info(f"账号初始化完成: 在线={online_count}/{len(sessions)}")

        if run_immediately:
            app.info("启动后立即执行一轮抓取")
            await run_round(sessions)
            if run_once:
                return
            await wait_with_cookie_refresh(sessions)
        else:
            await wait_until_hour_for_first_round()

        while scheduler.is_running():
            await run_round(sessions)
            if run_once:
                break
            await wait_with_cookie_refresh(sessions)
    finally:
        app.info("程序退出，关闭账号Context和Browser")
        await asyncio.gather(*(session.close() for session in sessions), return_exceptions=True)
