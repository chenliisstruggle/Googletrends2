"""CloakBrowser 异步抓取辅助函数。"""
import asyncio
import json
import random
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from cloakbrowser import launch, launch_async

from config.settings import timeout, user_agent

LOGS_DIR = Path("logs")
SCREENSHOTS_DIR = LOGS_DIR / "screenshots"
PROFILE_DIR = "./playwright_profile"
SAVE_SUCCESS_SCREENSHOTS = True

COOKIE_CHECK_URL = "https://trends.google.com/explore?geo=Worldwide&hl=en&date=now%207-d&gprop=news"
AVATAR_SELECTOR = (
    'a[href*="SignOutOptions"], '
    'button[href*="SignOutOptions"], '
    'a[aria-label^="Google Account"], '
    'button[aria-label^="Google Account"], '
    'a[aria-label*="Google Account:"], '
    'button[aria-label*="Google Account:"], '
    'img.gbii[src*="googleusercontent"], '
    'img.gbii[src*="lh3.google"]'
)

AVATAR_DETECT_SCRIPT = """
() => {
    const selectors = [
        'a[href*="SignOutOptions"]',
        'button[href*="SignOutOptions"]',
        'a[aria-label^="Google Account"]',
        'button[aria-label^="Google Account"]',
        'a[aria-label*="Google Account:"]',
        'button[aria-label*="Google Account:"]',
        'img.gbii[src*="googleusercontent"]',
        'img.gbii[src*="lh3.google"]'
    ];
    return selectors.some((selector) => document.querySelector(selector));
}
"""


class AccountLoggedOutError(Exception):
    """当前账号页面未检测到登录头像。"""

    def __init__(self, scene):
        self.scene = scene
        super().__init__(scene)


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


async def create_new_context_async(browser, new_proxy=None, storage_state=None):
    """创建账号隔离的 Context 和页面。"""
    context = await browser.new_context(
        proxy=new_proxy,
        storage_state=storage_state,
        user_agent=user_agent,
        viewport={"width": 1440, "height": 900},
        ignore_https_errors=True,
        extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    page = await context.new_page()
    return context, page


async def has_login_avatar_async(page):
    """用右上角账号头像入口判断当前页面是否处于登录状态。"""
    try:
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        #在浏览器里执行JS检测头像元素，避免Playwright的locator在页面结构微调后失效
        if await page.evaluate(AVATAR_DETECT_SCRIPT):
            return True
    except Exception:
        pass
    '''
    通过JavaScript在页面DOM里查找Google账号头像相关的元素：
    SignOutOptions链接（退出登录按钮）
    Google Account的aria-label（账号头像按钮）
    googleusercontent的图片（Google头像图片）
    只要找到任意一个 → 返回True（已登录）。失败则跳过（pass）。
    '''
    try:
        return await page.locator(AVATAR_SELECTOR).count() > 0
    except Exception:
        return False
    '''
    用Playwright的Locator API做同样的检测。
    这是第二步的备用方案：
    如果page.evaluate失败了（比如页面跨域限制），用Playwright原生的元素选择器再试一次。
    '''

async def _wait_fxqlme_response_text(page, url, account_name, logger, scene):
    # await page.goto+头像判断 → 属于监听块内部
    async with page.expect_response(
        lambda response: (
            "/_/TrendsUi/data/batchexecute" in response.url
            and "rpcids=fXqlme" in response.url
        ),
        timeout=timeout,
    ) as response_info:
        await page.goto(url, timeout=timeout, wait_until="domcontentloaded")

        if not await has_login_avatar_async(page):
            await _safe_screenshot(
                page,
                SCREENSHOTS_DIR / f"login_lost_{account_name or 'unknown'}_{scene}_{_now_ts()}.png",
                logger,
            )
            raise AccountLoggedOutError(scene)

    response = await response_info.value
    if response.status != 200:
        logger.warning(f"fXqlme状态异常:{response.status}")
        return None

    response_text = await response.text()
    if ")]}'" not in response_text:
        logger.error("fXqlme响应格式异常，缺少)]}'前缀")
        return None

    return response_text


async def fetch_with_page_async(context, page, url, retries=2, logger=None, account_name=None, state_path=None):
    """
    使用已有页面抓取 Trends Explore
    先监听 fXqlme 接口响应，再检查页面登录头像，最后返回原始文本。
    """
    if logger is None:
        from core.logger import app as logger
    try:
        from playwright._impl._errors import TargetClosedError
    except Exception:
        TargetClosedError = tuple()

    for attempt in range(1, retries + 1):
        try:
            response_text = await _wait_fxqlme_response_text(
                page,
                url,
                account_name,
                logger,
                "fetch",
            )
            if not response_text:
                continue

            if SAVE_SUCCESS_SCREENSHOTS:
                await _safe_screenshot(
                    page,
                    SCREENSHOTS_DIR / f"fetch_success_{account_name or 'unknown'}_{_now_ts()}.png",
                    logger,
            )

            if state_path:
                state = await context.storage_state()
                with Path(state_path).open("w", encoding="utf-8") as f:
                    json.dump(state, f, indent=2, ensure_ascii=False)
                logger.info("State更新成功")

            return response_text

        except AccountLoggedOutError:
            raise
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


async def refresh_account_cookies_async(context, page, account_name, logger, state_path=None):
    """
    通过现有Context和页面刷新单个账号State
    用fXqlme响应判断当前登录状态是否真正可用，成功后导出State
    """
    try:
        from playwright._impl._errors import TargetClosedError
    except Exception:
        TargetClosedError = tuple()

    try:
        response_text = await _wait_fxqlme_response_text(
            page,
            COOKIE_CHECK_URL,
            account_name,
            logger,
            "cookie_update",
        )
        if response_text and state_path:
            state = await context.storage_state()
            with Path(state_path).open("w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
            logger.info("State更新成功")
            return True

        await _safe_screenshot(
            page,
            SCREENSHOTS_DIR / f"state_update_bad_response_{account_name}_{_now_ts()}.png",
            logger,
        )
        return False
    except AccountLoggedOutError:
        raise
    except TargetClosedError as exc:
        logger.error(f"State更新页面已关闭:{type(exc).__name__}: {exc}")
        await _safe_screenshot(
            page,
            SCREENSHOTS_DIR / f"state_update_closed_{account_name}_{_now_ts()}.png",
            logger,
        )
        return False
    except Exception as exc:
        logger.error(f"State更新异常:{type(exc).__name__}: {exc}")
        await _safe_screenshot(
            page,
            SCREENSHOTS_DIR / f"state_update_error_{account_name}_{_now_ts()}.png",
            logger,
        )
        return False


def _launch_browser(proxy=None):
    browser = launch(
        headless=False,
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


def close_browser(browser, context, page):
    """兼容旧入口使用的同步关闭函数。"""
    page.close()
    context.close()
    browser.close()
