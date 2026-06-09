"""CloakBrowser 异步抓取辅助函数。"""
import asyncio
import json
import random
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from cloakbrowser import launch, launch_async

from config.settings import proxy as default_proxy
from config.settings import timeout, user_agent

LOGS_DIR = Path("logs")
SCREENSHOTS_DIR = LOGS_DIR / "screenshots"
PROFILE_DIR = "./playwright_profile"
SAVE_SUCCESS_SCREENSHOTS = True

COOKIE_CHECK_URL = "https://trends.google.com/explore?geo=Worldwide&hl=en&date=now%207-d&gprop=news"


def _now_ts():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def build_url(geo, date, gprop="web"):
    """构造 Google Trends Explore 页面 URL。"""
    params = [f"geo={geo}", f"date={quote(date)}", "hl=en"]
    if gprop and gprop != "web":
        params.append(f"gprop={gprop}")
    return f"https://trends.google.com/explore?{'&'.join(params)}"


async def launch_browser_async():
    """启动唯一的全局CloakBrowser实例。"""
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


async def create_new_context_async(browser, new_proxy=None):
    """创建账号隔离的 Context 和页面。"""
    context = await browser.new_context(
        proxy=new_proxy,
        user_agent=user_agent,
        viewport={"width": 1440, "height": 900},
        ignore_https_errors=True,
        extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    page = await context.new_page()
    return context, page


def _cookie_file(account_name=None):
    if account_name:
        return Path("cookies") / f"{account_name}.json"
    return Path("cookies.json")


async def load_cookies_async(context, account_name, logger=None):
    """把账号 Cookie 加载到异步 Playwright Context。"""
    if logger is None:
        from core.logger import app as logger

    cookie_path = _cookie_file(account_name)
    if not cookie_path.exists():
        logger.warning(f"Cookie文件不存在: {cookie_path}")
        return False

    try:
        with cookie_path.open("r", encoding="utf-8") as f:
            cookies = json.load(f)

        valid_samesite = {"Strict", "Lax", "None"}
        for cookie in cookies:
            if cookie.get("sameSite") not in valid_samesite:
                cookie["sameSite"] = "None"

        await context.add_cookies(cookies)
        logger.debug(f"Cookie加载成功: {cookie_path} ({len(cookies)}条)")
        return True
    except Exception as exc:
        logger.error(f"Cookie加载失败: {type(exc).__name__}: {exc}")
        return False


async def export_cookies_async(context, account_name=None, logger=None, quiet_success=False):
    """把当前 Context 的 Cookie 导出到账号 Cookie 文件。"""
    if logger is None:
        from core.logger import app as logger

    try:
        cookies = await context.cookies()
        if not cookies:
            logger.warning("没有可导出的Cookie")
            return False

        cookie_path = _cookie_file(account_name)
        cookie_path.parent.mkdir(parents=True, exist_ok=True)
        with cookie_path.open("w", encoding="utf-8") as f:
            json.dump(cookies, f, indent=2, ensure_ascii=False)

        if not quiet_success:
            logger.info(f"Cookie导出成功:{cookie_path}({len(cookies)}条)")
        return True
    except Exception as exc:
        logger.error(f"Cookie导出失败:{type(exc).__name__}: {exc}")
        return False


async def _print_cookie_plaintext(context, account_name, stage):
    if not hasattr(context, "cookies"):
        return
    try:
        cookies = await context.cookies()
        print(
            json.dumps(
                {
                    "stage": stage,
                    "account": account_name,
                    "cookies": cookies,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
    except Exception:
        pass


async def fetch_with_page_async(context, page, url, retries=2, logger=None, account_name=None):
    """
    使用已有页面抓取 Trends Explore
    用 expect_response 等待 fXqlme 接口响应，再返回原始文本。
    """
    if logger is None:
        from core.logger import app as logger
    try:
        from playwright._impl._errors import TargetClosedError
    except Exception:
        TargetClosedError = tuple()

    for attempt in range(1, retries + 1):
        try:
            async with page.expect_response(
                lambda response: "fXqlme" in response.url and response.status == 200,
                timeout=timeout,
            ) as response_info:
                await page.goto(url, timeout=timeout, wait_until="domcontentloaded")
                await asyncio.sleep(random.uniform(1.5, 2.5))

            response = await response_info.value
            response_text = await response.text()

            if SAVE_SUCCESS_SCREENSHOTS:
                await _safe_screenshot(
                    page,
                    SCREENSHOTS_DIR / f"fetch_success_{account_name or 'unknown'}_{_now_ts()}.png",
                    logger,
                )

            await export_cookies_async(
                context,
                account_name=account_name,
                logger=logger,
                quiet_success=True,
            )

            if ")]}'" in response_text:
                return response_text

            logger.error("fXqlme响应格式异常，缺少)]}'前缀")

        except TargetClosedError as exc:
            logger.warning(f"页面或Context已关闭 ({attempt}/{retries}): {type(exc).__name__}: {exc}")
            await _safe_screenshot(
                page,
                SCREENSHOTS_DIR / f"fetch_closed_{account_name or 'unknown'}_{_now_ts()}.png",
                logger,
            )
            if attempt >= retries:
                return None
        except Exception as exc:
            logger.warning(f"抓取异常({attempt}/{retries}):{type(exc).__name__}: {exc}")
            await _safe_screenshot(
                page,
                SCREENSHOTS_DIR / f"fetch_error_{account_name or 'unknown'}_{_now_ts()}.png",
                logger,
            )

        if attempt < retries:
            await asyncio.sleep(random.uniform(1.5, 2.5))

    return None


async def _safe_screenshot(page, path, logger):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        await page.screenshot(path=str(path), full_page=True, timeout=10000)
    except Exception as exc:
        logger.info(f"截图失败，已忽略:{type(exc).__name__}:{exc}")


async def refresh_account_cookies_async(context, page, account_name, logger):
    """
    通过现有Context和页面刷新单个账号Cookie
    用fXqlme响应判断当前Cookie是否真正可用，成功后导出Cookie
    """
    try:
        from playwright._impl._errors import TargetClosedError
    except Exception:
        TargetClosedError = tuple()

    try:
        async with page.expect_response(
            lambda response: "fXqlme" in response.url and response.status == 200,
            timeout=timeout,
        ) as response_info:
            await page.goto(COOKIE_CHECK_URL, timeout=timeout, wait_until="domcontentloaded")
            await asyncio.sleep(random.uniform(1.5, 2.5))

        response = await response_info.value
        response_text = await response.text()
        if ")]}'" in response_text:
            export_ok = await export_cookies_async(
                context,
                account_name=account_name,
                logger=logger,
                quiet_success=True,
            )
            if export_ok:
                await _print_cookie_plaintext(context, account_name, "cookie_update_context_success")
                await _safe_screenshot(
                    page,
                    SCREENSHOTS_DIR / f"cookieUpdate_ok_{account_name}_{_now_ts()}.png",
                    logger,
                )
                logger.info("Cookie更新成功")
            return export_ok

        logger.error("Cookie更新失败:fXqlme响应格式异常")
        await _print_cookie_plaintext(context, account_name, "cookie_update_context_bad_response")
        await _safe_screenshot(
            page,
            SCREENSHOTS_DIR / f"cookie_update_bad_response_{account_name}_{_now_ts()}.png",
            logger,
        )
        return False
    except TargetClosedError as exc:
        logger.error(f"Cookie更新页面已关闭:{type(exc).__name__}: {exc}")
        await _print_cookie_plaintext(context, account_name, "cookie_update_context_closed")
        await _safe_screenshot(
            page,
            SCREENSHOTS_DIR / f"cookie_update_closed_{account_name}_{_now_ts()}.png",
            logger,
        )
        return False
    except Exception as exc:
        logger.error(f"Cookie更新异常:{type(exc).__name__}: {exc}")
        await _print_cookie_plaintext(context, account_name, "cookie_update_context_error")
        await _safe_screenshot(
            page,
            SCREENSHOTS_DIR / f"cookie_update_error_{account_name}_{_now_ts()}.png",
            logger,
        )
        return False


def _launch_browser(proxy=None):
    browser = launch(
        headless=True,
        stealth_args=True,
        humanize=True,
        human_preset="careful",
        locale="en-US",
        timezone="America/New_York",
        geoip=True,
        proxy=proxy,
    )
    context = browser.new_context(
        viewport={"width": 1440, "height": 900},
        ignore_https_errors=True,
        user_agent=user_agent,
        extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    page = context.new_page()
    return browser, context, page


def init_browser_for_login():
    """启动check_login.py使用的登录和导出会话。"""
    return _launch_browser()


def init_browser(new_proxy=None):
    """兼容旧入口使用的同步抓取初始化函数。"""
    from core.cookie_manager import load_cookies
    from core.logger import app
    from core.proxy_manager import fetch_proxy

    proxy_to_use = new_proxy or fetch_proxy() or default_proxy
    proxy_text = proxy_to_use.get("server") if proxy_to_use else "无代理"
    app.info(f"同步浏览器初始化，代理={proxy_text}")
    browser, context, page = _launch_browser(proxy=proxy_to_use)
    load_cookies(context)
    return browser, context, page


def close_browser(browser, context, page):
    """兼容旧入口使用的同步关闭函数。"""
    page.close()
    context.close()
    browser.close()
