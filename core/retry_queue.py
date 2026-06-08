"""失败组合重试队列。"""
import asyncio
from dataclasses import dataclass


@dataclass
class RetryItem:
    combo: tuple
    from_account: str


class FailedRetryQueue:
    """失败组合共享队列，等待其它账号接手重试。"""

    def __init__(self):
        self._items = []
        self._lock = asyncio.Lock()

    async def put(self, item):
        async with self._lock:
            self._items.append(item)

    async def get_for(self, account_name):
        """取出第一个不是本账号提交的失败组合。"""
        async with self._lock:
            for idx, item in enumerate(self._items):
                if item.from_account != account_name:
                    return self._items.pop(idx)
        return None

    async def remaining(self):
        async with self._lock:
            return list(self._items)
