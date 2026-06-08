"""运行统计结构和统计日志。"""
from dataclasses import dataclass, field


@dataclass
class AccountRoundStats:
    account_name: str
    processed: int = 0
    success: int = 0
    failed: int = 0
    handed_off: int = 0
    retry_received: int = 0
    retry_success: int = 0
    retry_failed: int = 0


@dataclass
class SystemRoundStats:
    total_combos: int
    final_success: set = field(default_factory=set)
    final_failed: set = field(default_factory=set)
    handoff_retry: int = 0
    retry_success: int = 0
    retry_failed: int = 0


def log_account_round_stats(session, stats):
    """写入单账号本轮简洁统计。"""
    session.logger.info(
        "本轮账号统计: "
        f"处理={stats.processed}, 成功={stats.success}, 失败={stats.failed}, "
        f"移交={stats.handed_off}, 接手重试={stats.retry_received}, "
        f"重试成功={stats.retry_success}, 重试失败={stats.retry_failed}"
    )
