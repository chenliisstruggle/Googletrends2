"""CloakBrowser 抓取"""
import asyncio
import random
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from cloakbrowser import launch, launch_async
from config.settings import timeout, user_agent, proxy
from core.proxy_manager import fetch_proxy
from core.cookie_manager import load_cookies, export_cookies
from core.logger import app

#Playwright管理的profile目录
PROFILE_DIR = "./playwright_profile"
LOGS_DIR = Path("logs")
SCREENSHOTS_DIR = LOGS_DIR / "screenshots"

def build_url(geo, date, gprop="web"):
    """构造 Trends 探索页 URL"""
    params = [f"geo={geo}", f"date={quote(date)}", "hl=en"]
    if gprop and gprop != "web":
        params.append(f"gprop={gprop}")
    return f"https://trends.google.com/explore?{'&'.join(params)}"

def init_browser(new_proxy=None):
    """
    初始化CloakBrowser浏览器（爬虫用）
    - 启动时自动从代理服务获取新代理（首次一定拿一个新的）
    - 加载cookies.json维持登录态
    """
    proxy_to_use = new_proxy if new_proxy else fetch_proxy()
    if proxy_to_use:
        app.info(f"初始化浏览器，使用代理: {proxy_to_use['server']}")
    else:
        app.info("获取代理失败，回退使用settings中的proxy")
        proxy_to_use = proxy
    browser, context, page = _launch_browser(proxy=proxy_to_use)
    load_cookies(context)
    check_exit_ip(page)
    # export_cookies(context)
    return browser, context, page

def init_browser_for_login():
    """初始化浏览器（仅登录用，不加载 cookie，不预热）"""
    return _launch_browser()


def _launch_browser(proxy=None):
    """启动 CloakBrowser 浏览器（防检测配置）"""
    browser = launch(
        headless=True,
        stealth_args=True,         #隐藏自动化特征
        humanize=True,             #模拟真人行为
        human_preset="careful",    #更谨慎的类人模式
        locale="en-US",
        timezone="America/New_York",
        geoip=True,             #自动匹配代理IP的时区/地区
        proxy=proxy,           #代理（传None则不使用代理）
    )
    context = browser.new_context(
        viewport={"width": 1440, "height": 900},
        ignore_https_errors=True,
        user_agent=user_agent,
        extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    page = context.new_page()
    return browser, context, page

def check_exit_ip(page):
    """查看当前代理出口 IP"""
    try:
        page.goto("https://api.ipify.org", timeout=15000, wait_until="domcontentloaded")
        app.info(f"当前出口IP: {page.locator('body').inner_text()}")
    except Exception as e:
        app.info(f"获取IP失败: {e}")


def fetch_with_page(context, page, url, retries=2, logger=None):
    """
    使用已有page抓取数据
    新版探索页只有一个接口: /_/TrendsUi/data/batchexecute?rpcids=fXqlme
    使用 route 拦截响应，避免 greenlet 线程问题
    """
    if logger is None:
        from core.logger import app as logger
    from playwright._impl._errors import TargetClosedError

    for attempt in range(1, retries + 1):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        response_text = None

        def handle_response(response):
            nonlocal response_text
            if "fXqlme" in response.url and response.status == 200:
                response_text = response.text()

        try:
            page.on("response", handle_response)
            page.goto(url, timeout=timeout, wait_until="domcontentloaded")
            time.sleep(random.uniform(2, 3))

            # 等待响应到达，最多等待timeout秒
            wait_start = time.time()
            while response_text is None and (time.time() - wait_start) < timeout / 1000:
                time.sleep(0.1)

            # 响应已到，数据已渲染，再截图
            time.sleep(random.uniform(1.0, 2.5))
            page.screenshot(path=str(SCREENSHOTS_DIR / f"fetch_page_{ts}.png"), full_page=True)

            if response_text:
                result = export_cookies(context)
                logger.info(f"更新cookie返回：{result}")
                if ')]}' in response_text:
                    return response_text
                else:
                    logger.error("fXqlme响应格式异常")
            else:
                logger.warning(f"第{attempt}次尝试：未在{timeout/1000}秒内收到fXqlme响应")

        except TargetClosedError:
            #浏览器页面被意外关闭（崩溃、手动关闭等）
            try:
                page.screenshot(path=str(SCREENSHOTS_DIR / f"fetch_closed_{ts}.png"), full_page=True, timeout=7000)
            except Exception:
                pass
            if attempt < retries:
                time.sleep(random.uniform(2, 4))
                continue
            return None

        except Exception as e:
            # 超时（接口没返回）或其他错误
            try:
                page.screenshot(path=str(SCREENSHOTS_DIR / f"fetch_error_{ts}.png"), full_page=True, timeout=7000)
            except Exception:
                pass
            logger.exception(f"第{attempt}次尝试:{type(e).__name__}:{e}")

        finally:
            try:
                page.remove_listener("response", handle_response)
            except Exception:
                pass

        # 这次没拿到数据，等一会再试
        if attempt < retries:
            time.sleep(random.uniform(3, 4))

    return None

def close_browser(browser, context, page):
    """关闭浏览器"""
    page.close()
    context.close()
    browser.close()


def update_cookies():
    app.info("---等待过程中----开始更新cookies")
    browser, context, page = init_browser()
    URL= "https://trends.google.com/explore?geo=Worldwide&hl=zh-CN"
    fetch_with_page(context, page, url=URL)
    close_browser(browser, context, page)
    app.info("---等待过程中----本次更新cookies结束")


# ==================== Async 版本 ====================

async def launch_browser_async():
    """异步启动 CloakBrowser"""
    return await launch_async(
        headless=True,
        stealth_args=True,
        humanize=True,
        human_preset="careful",
        locale="en-US",
        timezone="America/New_York",
        geoip=True,
        proxy=None,
    )


async def create_new_context_async(browser, new_proxy):
    """异步创建 context 和 page"""
    context = await browser.new_context(
        proxy=new_proxy,
        user_agent=user_agent,
        viewport={"width": 1440, "height": 900},
        ignore_https_errors=True,
    )
    page = await context.new_page()
    return context, page


async def load_cookies_async(context, account_name, logger=None):
    """异步加载 cookies - 适用于 async context"""
    import json
    from pathlib import Path
    if logger is None:
        from core.logger import app as logger

    cookie_file = f"cookies/{account_name}.json"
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
            await context.add_cookies(cookies)
            logger.info(f"已从{cookie_file}加载{len(cookies)}cookie")
            return True
        except Exception as e:
            logger.error(f"加载cookie失败:{e}")
    return False


async def fetch_with_page_async(context, page, url, retries=2, logger=None):
    """异步抓取页面"""
    if logger is None:
        from core.logger import app as logger

    for attempt in range(1, retries + 1):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        response_text = None
        response_received = asyncio.Event()

        async def handle_response(response):
            nonlocal response_text
            if "fXqlme" in response.url and response.status == 200:
                response_text = await response.text()
                response_received.set()

        try:
            page.on("response", handle_response)
            await page.goto(url, timeout=timeout, wait_until="domcontentloaded")
            await asyncio.sleep(random.uniform(2, 3))

            # 等待响应，最多等待 timeout 秒
            wait_start = time.time()
            while not response_received.is_set() and (time.time() - wait_start) < timeout / 1000:
                await asyncio.sleep(0.1)

            await asyncio.sleep(random.uniform(1.0, 2.5))
            await page.screenshot(path=str(SCREENSHOTS_DIR / f"fetch_page_{ts}.png"), full_page=True)

            if response_text:
                if ')]}' in response_text:
                    return response_text
                else:
                    logger.error("fXqlme响应格式异常")
            else:
                logger.warning(f"未收到fXqlme响应({attempt}/{retries})")

        except Exception as e:
            logger.warning(f"{type(e).__name__}:{str(e)}")

        finally:
            try:
                page.remove_listener("response", handle_response)
            except Exception:
                pass

        if attempt < retries:
            await asyncio.sleep(random.uniform(3, 4))

    return None


async def export_cookies_async(context, account_name=None):
    """异步导出 cookies"""
    import json
    cookies = await context.cookies()
    if cookies:
        cookie_file = f"cookies/{account_name}.json" if account_name else "cookies.json"
        try:
            with open(cookie_file, "w", encoding="utf-8") as f:
                json.dump(cookies, f, indent=2, ensure_ascii=False)
            return True
        except Exception:
            return False
    return False



async def update_account_cookie_async(browser, account_name, logger):
    """更新单个账号cookie（复用传入的 browser，只开关 context）"""
    proxy = await asyncio.to_thread(fetch_proxy)
    logger.info(f"更新cookie(代理:{proxy['server']})")
    context, page = await create_new_context_async(browser, proxy)
    await load_cookies_async(context, account_name, logger=logger)
    await fetch_with_page_async(context, page, "https://trends.google.com/explore?geo=Worldwide&hl=zh-CN", logger=logger)
    await export_cookies_async(context, account_name)
    await page.close()
    await context.close()
    logger.info("更新cookie成功")


async def cookie_update_loop(browser, account_name, logger, total_seconds):
    """账号独立的cookie更新循环（复用传入的 browser）"""
    from core.scheduler import running
    start_time = time.time()
    next_update = start_time + 300  # 5分钟后第一次更新
    end_time = start_time + total_seconds

    while running:
        now = time.time()
        if now >= end_time:
            break
        if now >= next_update:
            try:
                await update_account_cookie_async(browser, account_name, logger)
            except Exception as e:
                logger.error(f"更新cookie异常:{e}")
            next_update += 300
        sleep_time = min(1, next_update - now)
        if sleep_time > 0:
            await asyncio.sleep(sleep_time)
    