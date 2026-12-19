import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Any, Optional, Tuple
import httpx

from .helpers import DEFAULT_USER_AGENT

_shared_client: Optional[httpx.AsyncClient] = None


def _build_client() -> httpx.AsyncClient:
    limits = httpx.Limits(max_connections=100, max_keepalive_connections=30, keepalive_expiry=30.0)
    return httpx.AsyncClient(
        headers={"User-Agent": DEFAULT_USER_AGENT},
        timeout=httpx.Timeout(8.0, connect=4.0),
        follow_redirects=True,
        verify=False,
        limits=limits,
    )


async def init_http_client() -> httpx.AsyncClient:
    """Khởi tạo shared AsyncClient khi ứng dụng bắt đầu."""
    global _shared_client
    if _shared_client is None or _shared_client.is_closed:
        _shared_client = _build_client()
    return _shared_client


async def close_http_client() -> None:
    """Đóng shared AsyncClient khi tắt ứng dụng."""
    global _shared_client
    if _shared_client is not None and not _shared_client.is_closed:
        await _shared_client.aclose()
    _shared_client = None


@asynccontextmanager
async def get_http_client():
    """Trả về shared AsyncClient; tự tạo tạm thời nếu chạy ngoài lifespan (vd: unit test)."""
    if _shared_client is not None and not _shared_client.is_closed:
        yield _shared_client
    else:
        async with _build_client() as temp_client:
            yield temp_client


class TTLCache:
    """Bộ nhớ đệm nhẹ có giới hạn kích thước (LRU) và thời gian sống (TTL)."""

    def __init__(self, max_size: int = 512, ttl_seconds: int = 300):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._store: OrderedDict[str, Tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Optional[Any]:
        item = self._store.get(key)
        if item is None:
            return None
        expires_at, value = item
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return value

    def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        ttl = self.ttl_seconds if ttl_seconds is None else ttl_seconds
        expires_at = time.monotonic() + ttl
        if key in self._store:
            self._store.move_to_end(key)
        self._store[key] = (expires_at, value)
        while len(self._store) > self.max_size:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()
