import asyncio
import json
import random
from pathlib import Path

from config.settings import accounts, proxy as fallback_proxy, timeout
from core.fetcher import (
    COOKIE_CHECK_URL,
    create_new_context_async,
    has_login_avatar_async,
    launch_browser_async,
)
from core.proxy_manager import fetch_proxy


def cookie_path_for(account):
    return Path("cookies") / f"{account['name']}.json"


def state_path_for(account):
    return Path(account["state"])


def read_cookies(cookie_path):
    with cookie_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    raw_cookies = data.get("cookies", []) if isinstance(data, dict) else data
    return normalize_cookies(raw_cookies)


def normalize_cookies(raw_cookies):
    allowed_keys = {
        "name",
        "value",
        "domain",
        "path",
        "expires",
        "httpOnly",
        "secure",
        "sameSite",
    }
    same_site_map = {
        "unspecified": None,
        "no_restriction": "None",
        "none": "None",
        "lax": "Lax",
        "strict": "Strict",
    }

    cookies = []
    for raw_cookie in raw_cookies:
        cookie = {key: raw_cookie[key] for key in allowed_keys if key in raw_cookie}

        if "expirationDate" in raw_cookie and "expires" not in cookie:
            cookie["expires"] = raw_cookie["expirationDate"]

        if "path" not in cookie:
            cookie["path"] = "/"

        same_site = cookie.get("sameSite")
        if isinstance(same_site, str):
            mapped = same_site_map.get(same_site.lower(), same_site)
            if mapped is None:
                cookie.pop("sameSite", None)
            else:
                cookie["sameSite"] = mapped

        if cookie.get("name") and cookie.get("value") and cookie.get("domain"):
            cookies.append(cookie)

    return cookies


async def create_context_with_proxy(browser, account_name):
    proxy = await asyncio.to_thread(fetch_proxy)
    if not proxy:
        proxy = fallback_proxy
        print(f"[{account_name}] 代理接口失败，使用兜底代理: {proxy.get('server')}", flush=True)

    print(f"[{account_name}] 创建Context，代理={proxy.get('server')}", flush=True)
    return await create_new_context_async(browser, proxy, storage_state=None)


async def verify_cookie_login(page):
    await page.goto(COOKIE_CHECK_URL, timeout=timeout, wait_until="domcontentloaded")
    await asyncio.sleep(random.uniform(2, 3))
    return await has_login_avatar_async(page)


async def export_state(context, state_path):
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state = await context.storage_state()
    with state_path.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


async def close_context_page(context, page):
    try:
        if page and not page.is_closed():
            await page.close()
    except Exception:
        pass

    try:
        if context:
            await context.close()
    except Exception:
        pass


async def init_account_state(browser, account):
    account_name = account["name"]
    cookie_path = cookie_path_for(account)
    state_path = state_path_for(account)
    context = None
    page = None

    try:
        if not cookie_path.exists():
            print(f"[{account_name}] Cookie文件不存在: {cookie_path}", flush=True)
            return False

        cookies = read_cookies(cookie_path)
        if not cookies:
            print(f"[{account_name}] Cookie为空或格式不正确: {cookie_path}", flush=True)
            return False

        context, page = await create_context_with_proxy(browser, account_name)
        await context.add_cookies(cookies)
        print(f"[{account_name}] Cookie加载成功: {cookie_path} ({len(cookies)}条)", flush=True)

        if not await verify_cookie_login(page):
            print(f"[{account_name}] Cookie验证失败，未导出State", flush=True)
            return False

        await export_state(context, state_path)
        print(f"[{account_name}] State导出成功: {state_path}", flush=True)
        return True

    except Exception as exc:
        print(f"[{account_name}] State初始化失败: {type(exc).__name__}: {exc}", flush=True)
        return False

    finally:
        await close_context_page(context, page)


async def main():
    browser = await launch_browser_async()
    success = 0
    failed = 0

    try:
        for account in accounts:
            ok = await init_account_state(browser, account)
            if ok:
                success += 1
            else:
                failed += 1
    finally:
        await browser.close()

    print(f"全部账号State初始化结束: 成功={success}, 失败={failed}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
