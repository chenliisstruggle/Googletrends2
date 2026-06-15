import asyncio
import unittest
from datetime import datetime, timedelta

from core import fetcher
from core import runtime
from core import scheduler


class _NullLogger:
    def info(self, _msg):
        pass

    def warning(self, _msg):
        pass

    def error(self, _msg):
        pass


class _Session:
    def __init__(self, name):
        self.name = name
        self.logger = _NullLogger()
        self.online = True
        self.disabled = False
        self.disabled_reason = None

    async def ensure_ready(self):
        if self.disabled:
            return False
        return True

    async def mark_login_lost(self, scene):
        self.disabled = True
        self.disabled_reason = scene
        self.online = False


class _RefreshSession:
    def __init__(self, name, calls):
        self.name = name
        self.online = True
        self.calls = calls

    async def refresh_cookies(self):
        self.calls.append(runtime.datetime.now())
        return True


class _Response:
    def __init__(self, text, status=200):
        self._text = text
        self.status = status

    async def text(self):
        return self._text


class _ExpectResponse:
    def __init__(self, response):
        self._response = response

    @property
    async def value(self):
        return self._response

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


class _AvatarLocator:
    def __init__(self, visible=True):
        self.visible = visible

    def first(self):
        return self

    async def count(self):
        return 1 if self.visible else 0

    async def is_visible(self, timeout=None):
        return self.visible


class _CookieCheckPage:
    def __init__(self, response_text=")]}'\n[]", fail=False, logged_in=True, status=200):
        self.urls = []
        self.response_text = response_text
        self.fail = fail
        self.logged_in = logged_in
        self.status = status
        self.closed = False

    def expect_response(self, *_args, **_kwargs):
        if self.fail:
            raise TimeoutError("no fXqlme")
        return _ExpectResponse(_Response(self.response_text, status=self.status))

    async def wait_for_response(self, *_args, **_kwargs):
        if self.fail:
            raise TimeoutError("no fXqlme")
        return _Response(self.response_text, status=self.status)

    def locator(self, *_args, **_kwargs):
        return _AvatarLocator(self.logged_in)

    async def goto(self, url, timeout=None, wait_until=None):
        self.urls.append(url)

    async def wait_for_timeout(self, _timeout):
        pass

    async def screenshot(self, **_kwargs):
        pass

    def is_closed(self):
        return self.closed

    async def close(self):
        self.closed = True


class _CloseableContext:
    def __init__(self, name):
        self.name = name
        self.closed = False

    async def close(self):
        self.closed = True


class _CloseableBrowser:
    def __init__(self):
        self.closed = False

    async def close(self):
        self.closed = True


class RuntimeLogicTest(unittest.IsolatedAsyncioTestCase):
    def test_seconds_until_next_hour(self):
        now = datetime(2026, 6, 6, 9, 8, 0)
        self.assertEqual(scheduler.seconds_until_next_hour(now), 3120)

        now = datetime(2026, 6, 6, 9, 55, 1)
        self.assertEqual(scheduler.seconds_until_next_hour(now), 299)

    def test_cookie_refresh_window_boundary(self):
        self.assertTrue(runtime.can_refresh_cookies(runtime.STOP_REFRESH_BEFORE_HOUR_SECONDS))
        self.assertFalse(runtime.can_refresh_cookies(runtime.STOP_REFRESH_BEFORE_HOUR_SECONDS - 0.01))

    def test_schedule_now_runs_immediately_and_keeps_looping(self):
        self.assertEqual(
            runtime.resolve_run_mode(schedule=True, now=True),
            (True, False),
        )

    def test_now_without_schedule_runs_once_and_exits(self):
        self.assertEqual(
            runtime.resolve_run_mode(schedule=False, now=True),
            (True, True),
        )

    async def test_wait_cookie_refresh_until_final_window(self):
        start = datetime(2026, 6, 6, 9, 8, 0)
        end_at = datetime(2026, 6, 6, 10, 0, 0)
        clock = {"now": start}
        refresh_calls = []

        class FakeDatetime:
            @classmethod
            def now(cls):
                return clock["now"]

        async def fake_sleep(seconds):
            clock["now"] += timedelta(seconds=seconds)

        original_datetime = runtime.datetime
        original_time = runtime.time.time
        original_sleep = runtime.asyncio.sleep
        original_next_hour_at = runtime.scheduler.next_hour_at
        original_is_running = runtime.scheduler.is_running
        original_refresh_interval = runtime.COOKIE_REFRESH_INTERVAL_SECONDS

        runtime.datetime = FakeDatetime
        runtime.time.time = lambda: clock["now"].timestamp()
        runtime.asyncio.sleep = fake_sleep
        runtime.scheduler.next_hour_at = lambda: end_at
        runtime.scheduler.is_running = lambda: clock["now"] < end_at
        runtime.COOKIE_REFRESH_INTERVAL_SECONDS = 600
        try:
            await runtime.wait_with_cookie_refresh([_RefreshSession("A", refresh_calls)])
        finally:
            runtime.datetime = original_datetime
            runtime.time.time = original_time
            runtime.asyncio.sleep = original_sleep
            runtime.scheduler.next_hour_at = original_next_hour_at
            runtime.scheduler.is_running = original_is_running
            runtime.COOKIE_REFRESH_INTERVAL_SECONDS = original_refresh_interval

        self.assertEqual(
            [call.strftime("%H:%M") for call in refresh_calls],
            ["09:18", "09:28", "09:38", "09:48"],
        )
        self.assertTrue(
            all(
                (end_at - call).total_seconds() >= runtime.STOP_REFRESH_BEFORE_HOUR_SECONDS
                for call in refresh_calls
            )
        )

    def test_distribute_25_combinations_evenly(self):
        sessions = [_Session("A"), _Session("B"), _Session("C")]
        combinations = [(idx, "now 7-d", "web") for idx in range(25)]

        queues = runtime.distribute_combinations(sessions, combinations)

        self.assertEqual(sum(len(queue) for queue in queues.values()), 25)
        self.assertEqual([len(queues[name]) for name in ["A", "B", "C"]], [9, 8, 8])

    def test_all_combinations_skips_known_empty_combo(self):
        combinations = runtime.all_combinations()

        self.assertNotIn(("TZ", "now 7-d", "froogle"), combinations)
        self.assertEqual(len(combinations), 24)

    async def test_failed_retry_queue_skips_own_combo(self):
        combo = ("US", "now 7-d", "web")
        retry_queue = runtime.FailedRetryQueue()
        item = runtime.RetryItem(combo=combo, from_account="A")

        await retry_queue.put(item)

        self.assertIsNone(await retry_queue.get_for("A"))
        self.assertEqual(await retry_queue.get_for("B"), item)

    async def test_failed_combo_gets_one_other_account_retry_success(self):
        combo = ("US", "now 7-d", "web")
        attempts = []

        async def fake_process_combo(session, _combo, stats):
            stats.processed += 1
            attempts.append(session.name)
            if session.name == "B":
                stats.success += 1
                return True
            stats.failed += 1
            return False

        stats = await self._run_one_retry_case(combo, fake_process_combo)

        self.assertEqual(attempts, ["A", "B"])
        self.assertEqual(len(stats.final_success), 1)
        self.assertEqual(len(stats.final_failed), 0)
        self.assertEqual(stats.handoff_retry, 1)
        self.assertEqual(stats.retry_success, 1)

    async def test_failed_combo_gets_one_other_account_retry_failure(self):
        combo = ("US", "now 7-d", "web")
        attempts = []

        async def fake_process_combo(session, _combo, stats):
            stats.processed += 1
            stats.failed += 1
            attempts.append(session.name)
            return False

        stats = await self._run_one_retry_case(combo, fake_process_combo)

        self.assertEqual(attempts, ["A", "B"])
        self.assertEqual(len(stats.final_success), 0)
        self.assertEqual(len(stats.final_failed), 1)
        self.assertEqual(stats.handoff_retry, 1)
        self.assertEqual(stats.retry_failed, 1)

    async def test_failed_retry_exception_is_recorded_final_failure(self):
        combo = ("US", "now 7-d", "web")
        attempts = []

        async def fake_process_combo(session, _combo, stats):
            stats.processed += 1
            attempts.append(session.name)
            if session.name == "B":
                raise RuntimeError("boom")
            stats.failed += 1
            return False

        stats = await self._run_one_retry_case(combo, fake_process_combo)

        self.assertEqual(attempts, ["A", "B"])
        self.assertEqual(len(stats.final_success), 0)
        self.assertEqual(len(stats.final_failed), 1)
        self.assertEqual(stats.handoff_retry, 1)
        self.assertEqual(stats.retry_failed, 1)

    async def test_run_round_retries_failed_combo_from_other_account(self):
        combo_a = ("US", "now 7-d", "web")
        combo_b = ("MX", "now 7-d", "web")
        attempts = []

        async def fake_process_combo(session, combo, stats):
            stats.processed += 1
            attempts.append((session.name, combo))
            if session.name == "A" and combo == combo_a:
                stats.failed += 1
                return False
            stats.success += 1
            return True

        original_process_combo = runtime.process_combo
        original_all_combinations = runtime.all_combinations
        original_uniform = runtime.random.uniform
        runtime.process_combo = fake_process_combo
        runtime.all_combinations = lambda: [combo_a, combo_b]
        runtime.random.uniform = lambda *_args: 0
        try:
            system_stats, account_stats = await runtime.run_round([_Session("A"), _Session("B")])
        finally:
            runtime.process_combo = original_process_combo
            runtime.all_combinations = original_all_combinations
            runtime.random.uniform = original_uniform

        self.assertEqual(attempts, [("A", combo_a), ("B", combo_b), ("B", combo_a)])
        self.assertEqual(len(system_stats.final_success), 2)
        self.assertEqual(len(system_stats.final_failed), 0)
        self.assertEqual(system_stats.handoff_retry, 1)
        self.assertEqual(system_stats.retry_success, 1)
        self.assertEqual({stats.account_name for stats in account_stats}, {"A", "B"})

    async def test_run_round_single_account_records_final_failure_without_retry(self):
        combo = ("US", "now 7-d", "web")
        attempts = []

        async def fake_process_combo(session, combo_arg, stats):
            stats.processed += 1
            stats.failed += 1
            attempts.append((session.name, combo_arg))
            return False

        original_process_combo = runtime.process_combo
        original_all_combinations = runtime.all_combinations
        original_uniform = runtime.random.uniform
        runtime.process_combo = fake_process_combo
        runtime.all_combinations = lambda: [combo]
        runtime.random.uniform = lambda *_args: 0
        try:
            system_stats, account_stats = await runtime.run_round([_Session("A")])
        finally:
            runtime.process_combo = original_process_combo
            runtime.all_combinations = original_all_combinations
            runtime.random.uniform = original_uniform

        self.assertEqual(attempts, [("A", combo)])
        self.assertEqual(len(system_stats.final_success), 0)
        self.assertEqual(len(system_stats.final_failed), 1)
        self.assertEqual(system_stats.handoff_retry, 0)
        self.assertEqual(system_stats.retry_failed, 0)
        self.assertEqual(len(account_stats), 1)

    async def test_refresh_account_cookies_async_exports_when_fxqlme_valid(self):
        page = _CookieCheckPage(response_text=")]}'\nvalid")
        original_sleep = fetcher.asyncio.sleep
        export_called = False

        class FakeContext:
            async def storage_state(self, **_kwargs):
                nonlocal export_called
                export_called = True

        async def fake_sleep(_seconds):
            pass

        fetcher.asyncio.sleep = fake_sleep
        try:
            ok = await fetcher.refresh_account_cookies_async(
                FakeContext(), page, "account_1", _NullLogger(), state_path="states/state1.json"
            )
        finally:
            fetcher.asyncio.sleep = original_sleep

        self.assertTrue(ok)
        self.assertEqual(page.urls, [fetcher.COOKIE_CHECK_URL])
        self.assertTrue(export_called)

    async def test_refresh_account_cookies_async_returns_false_when_no_fxqlme(self):
        page = _CookieCheckPage(fail=True)
        original_sleep = fetcher.asyncio.sleep

        async def fake_sleep(_seconds):
            pass

        fetcher.asyncio.sleep = fake_sleep
        try:
            ok = await fetcher.refresh_account_cookies_async(object(), page, "account_1", _NullLogger())
        finally:
            fetcher.asyncio.sleep = original_sleep

        self.assertFalse(ok)

    async def test_refresh_account_cookies_async_returns_false_when_fxqlme_status_not_200(self):
        page = _CookieCheckPage(status=429)

        class FakeContext:
            async def storage_state(self, **_kwargs):
                raise AssertionError("429时不应该写入State")

        ok = await fetcher.refresh_account_cookies_async(
            FakeContext(), page, "account_1", _NullLogger(), state_path="states/state1.json"
        )

        self.assertFalse(ok)

    async def test_refresh_account_cookies_async_raises_when_login_avatar_missing(self):
        page = _CookieCheckPage(logged_in=False)
        original_sleep = fetcher.asyncio.sleep

        async def fake_sleep(_seconds):
            pass

        fetcher.asyncio.sleep = fake_sleep
        try:
            with self.assertRaises(fetcher.AccountLoggedOutError) as caught:
                await fetcher.refresh_account_cookies_async(object(), page, "account_1", _NullLogger())
        finally:
            fetcher.asyncio.sleep = original_sleep

        self.assertEqual(caught.exception.scene, "state_update")

    async def test_account_cookie_refresh_marks_session_disabled_when_login_lost(self):
        session = runtime.AccountSession(_CloseableBrowser(), {"name": "account_1", "state": "states/state1.json"})

        async def fake_refresh(_context, _page, _name, _logger, **_kwargs):
            raise fetcher.AccountLoggedOutError("cookie_update")

        async def fake_create_context(_browser, _proxy, storage_state=None):
            return _CloseableContext("context"), _CookieCheckPage()

        original_refresh = runtime.refresh_account_cookies_async
        original_fetch_proxy = runtime.fetch_proxy
        original_create_context = runtime.create_new_context_async
        runtime.refresh_account_cookies_async = fake_refresh
        runtime.fetch_proxy = lambda: {"server": "socks5://candidate:1080"}
        runtime.create_new_context_async = fake_create_context
        session.online = True
        try:
            ok = await session.refresh_cookies()
        finally:
            runtime.refresh_account_cookies_async = original_refresh
            runtime.fetch_proxy = original_fetch_proxy
            runtime.create_new_context_async = original_create_context

        self.assertFalse(ok)
        self.assertTrue(session.disabled)
        self.assertFalse(session.online)
        self.assertEqual(session.disabled_reason, "login_lost")

    async def test_primary_tasks_stop_and_handoff_remaining_when_login_lost(self):
        combos = [
            ("US", "now 7-d", "web"),
            ("MX", "now 7-d", "web"),
            ("ZA", "now 7-d", "web"),
        ]
        session = _Session("A")
        account_stats = runtime.AccountRoundStats("A")
        system_stats = runtime.SystemRoundStats(total_combos=len(combos))
        retry_queue = runtime.FailedRetryQueue()

        async def fake_process_combo(_session, _combo, _stats):
            _stats.processed += 1
            raise fetcher.AccountLoggedOutError("fetch")

        original_process_combo = runtime.process_combo
        original_uniform = runtime.random.uniform
        runtime.process_combo = fake_process_combo
        runtime.random.uniform = lambda *_args: 0
        try:
            await runtime.run_primary_tasks(
                session,
                combos,
                account_stats,
                system_stats,
                True,
                retry_queue,
            )
        finally:
            runtime.process_combo = original_process_combo
            runtime.random.uniform = original_uniform

        remaining = await retry_queue.remaining()
        self.assertTrue(session.disabled)
        self.assertEqual(account_stats.processed, 1)
        self.assertEqual(account_stats.failed, 1)
        self.assertEqual(account_stats.handed_off, 3)
        self.assertEqual(system_stats.handoff_retry, 3)
        self.assertEqual([item.combo for item in remaining], combos)

    async def test_account_cookie_refresh_rebuilds_each_attempt_and_closes_after_success(self):
        session = runtime.AccountSession(_CloseableBrowser(), {"name": "account_1", "state": "states/state1.json"})
        calls = []
        created = []
        contexts = []
        pages = []
        proxies = [
            {"server": "socks5://first:1080"},
            {"server": "socks5://second:1080"},
        ]

        async def fake_refresh(_context, _page, _name, _logger, **_kwargs):
            calls.append((_context, _page))
            return len(calls) == 2

        async def fake_create_context(_browser, proxy, storage_state=None):
            created.append(proxy)
            context = _CloseableContext(f"context_{len(created)}")
            page = _CookieCheckPage()
            contexts.append(context)
            pages.append(page)
            return context, page

        original_refresh = runtime.refresh_account_cookies_async
        original_fetch_proxy = runtime.fetch_proxy
        original_create_context = runtime.create_new_context_async
        runtime.refresh_account_cookies_async = fake_refresh
        runtime.fetch_proxy = lambda: proxies.pop(0)
        runtime.create_new_context_async = fake_create_context
        session.online = True
        try:
            ok = await session.refresh_cookies()
        finally:
            runtime.refresh_account_cookies_async = original_refresh
            runtime.fetch_proxy = original_fetch_proxy
            runtime.create_new_context_async = original_create_context

        self.assertTrue(ok)
        self.assertEqual(len(calls), 2)
        self.assertEqual(created, [
            {"server": "socks5://first:1080"},
            {"server": "socks5://second:1080"},
        ])
        self.assertTrue(all(context.closed for context in contexts))
        self.assertTrue(all(page.closed for page in pages))
        self.assertIsNone(session.context)
        self.assertIsNone(session.page)

    async def test_account_cookie_refresh_closes_context_when_all_attempts_fail(self):
        session = runtime.AccountSession(_CloseableBrowser(), {"name": "account_1", "state": "states/state1.json"})
        calls = []
        contexts = []
        pages = []

        async def fake_refresh(_context, _page, _name, _logger, **_kwargs):
            calls.append((_context, _page))
            return False

        async def fake_create_context(_browser, _proxy, storage_state=None):
            context = _CloseableContext(f"context_{len(contexts) + 1}")
            page = _CookieCheckPage()
            contexts.append(context)
            pages.append(page)
            return context, page

        original_refresh = runtime.refresh_account_cookies_async
        original_fetch_proxy = runtime.fetch_proxy
        original_create_context = runtime.create_new_context_async
        runtime.refresh_account_cookies_async = fake_refresh
        runtime.fetch_proxy = lambda: {"server": "socks5://candidate:1080"}
        runtime.create_new_context_async = fake_create_context
        session.online = True
        try:
            ok = await session.refresh_cookies()
        finally:
            runtime.refresh_account_cookies_async = original_refresh
            runtime.fetch_proxy = original_fetch_proxy
            runtime.create_new_context_async = original_create_context

        self.assertFalse(ok)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(context.closed for context in contexts))
        self.assertTrue(all(page.closed for page in pages))
        self.assertIsNone(session.context)
        self.assertIsNone(session.page)

    async def test_account_context_uses_fallback_proxy_when_provider_fails(self):
        session = runtime.AccountSession(_CloseableBrowser(), {"name": "account_1"})
        seen = {}
        original_fetch_proxy = runtime.fetch_proxy
        original_create_context = runtime.create_new_context_async
        original_fallback_proxy = runtime.fallback_proxy

        class Page:
            def is_closed(self):
                return False

        async def fake_create_context(_browser, proxy, storage_state=None):
            seen["proxy"] = proxy
            return _CloseableContext("fallback"), Page()

        runtime.fetch_proxy = lambda: None
        runtime.create_new_context_async = fake_create_context
        runtime.fallback_proxy = {"server": "socks5://fallback:1080"}
        try:
            await session.rebuild_context("test")
        finally:
            await session.close_context()
            runtime.fetch_proxy = original_fetch_proxy
            runtime.create_new_context_async = original_create_context
            runtime.fallback_proxy = original_fallback_proxy

        self.assertEqual(seen["proxy"], {"server": "socks5://fallback:1080"})

    async def test_retry_items_are_final_failed_in_single_account_mode(self):
        combo = ("US", "now 7-d", "web")
        attempts = []

        async def fake_process_combo(session, _combo, stats):
            stats.processed += 1
            stats.failed += 1
            attempts.append(session.name)
            return False

        original = runtime.process_combo
        original_uniform = runtime.random.uniform
        runtime.process_combo = fake_process_combo
        runtime.random.uniform = lambda *_args: 0
        try:
            stats = runtime.SystemRoundStats(total_combos=1)
            account_stats = runtime.AccountRoundStats("A")
            retry_queue = runtime.FailedRetryQueue()

            await runtime.run_primary_tasks(
                _Session("A"),
                [combo],
                account_stats,
                stats,
                False,
                retry_queue,
            )
        finally:
            runtime.process_combo = original
            runtime.random.uniform = original_uniform

        self.assertEqual(attempts, ["A"])
        self.assertEqual(len(stats.final_failed), 1)
        self.assertEqual(await retry_queue.remaining(), [])

    async def _run_one_retry_case(self, combo, fake_process_combo):
        original = runtime.process_combo
        original_uniform = runtime.random.uniform
        runtime.process_combo = fake_process_combo
        runtime.random.uniform = lambda *_args: 0
        try:
            sessions = [_Session("A"), _Session("B"), _Session("C")]
            retry_queue = runtime.FailedRetryQueue()
            all_primary_done = asyncio.Event()
            stats = runtime.SystemRoundStats(total_combos=1)
            stats_by_account = {
                session.name: runtime.AccountRoundStats(session.name)
                for session in sessions
            }

            await runtime.run_primary_tasks(
                sessions[0],
                [combo],
                stats_by_account["A"],
                stats,
                True,
                retry_queue,
            )
            self.assertIsNone(await retry_queue.get_for("A"))
            remaining = await retry_queue.remaining()
            self.assertEqual(len(remaining), 1)
            all_primary_done.set()

            await runtime.run_retry_from_queue(
                sessions[1],
                retry_queue,
                all_primary_done,
                stats_by_account["B"],
                stats,
            )
            self.assertEqual(await retry_queue.remaining(), [])
            return stats
        finally:
            runtime.process_combo = original
            runtime.random.uniform = original_uniform
