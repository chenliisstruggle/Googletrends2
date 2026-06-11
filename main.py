"""Google Trends 抓取程序入口。"""
import argparse
import asyncio

from core.runtime import (
    AccountSession,
    AccountRoundStats,
    FailedRetryQueue,
    RetryItem,
    SystemRoundStats,
    all_combinations,
    can_refresh_cookies,
    distribute_combinations,
    process_combo,
    resolve_run_mode,
    run_all_async,
    run_primary_tasks,
    run_retry_from_queue,
    run_round,
    wait_with_cookie_refresh,
)


def main():
    """解析命令行参数并启动运行逻辑。"""
    parser = argparse.ArgumentParser(description="Google Trends 异步抓取程序")
    parser.add_argument("--schedule", action="store_true", help="整点循环模式；配合--now时先立即跑一轮再继续循环")
    parser.add_argument("--now", action="store_true", help="启动后立即跑一轮；不带--schedule时跑完退出")
    args = parser.parse_args()
    run_immediately, run_once = resolve_run_mode(schedule=args.schedule, now=args.now)

    asyncio.run(run_all_async(run_once=run_once, run_immediately=run_immediately))
    '''
  
    '''

if __name__ == "__main__":
    main()
