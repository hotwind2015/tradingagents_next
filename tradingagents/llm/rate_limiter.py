"""同步 RPM 限流器，线程安全，供 OpenAICompatibleClient 使用"""

from __future__ import annotations

import threading
import time
from typing import Optional


class RPMLimiter:
    """固定间隔 RPM 限流器（简化版令牌桶）"""
    
    def __init__(self, rpm: int = 35):
        if rpm <= 0:
            raise ValueError("rpm 必须 > 0")
        self.interval = 60.0 / rpm
        self._lock = threading.Lock()
        self._last_time = 0.0
    
    def wait(self) -> None:
        """阻塞直到可发送请求"""
        with self._lock:
            now = time.monotonic()
            wait_time = self.interval - (now - self._last_time)
            if wait_time > 0:
                time.sleep(wait_time)
            self._last_time = time.monotonic()
    
    def try_acquire(self) -> bool:
        """非阻塞尝试获取令牌"""
        with self._lock:
            now = time.monotonic()
            if now - self._last_time >= self.interval:
                self._last_time = now
                return True
            return False


# 全局单例（单进程内共享）
_global_limiter: Optional[RPMLimiter] = None
_limiter_lock = threading.Lock()


def get_global_limiter(rpm: int = 35) -> RPMLimiter:
    """获取全局限流器单例"""
    global _global_limiter
    with _limiter_lock:
        if _global_limiter is None:
            _global_limiter = RPMLimiter(rpm)
        return _global_limiter


def set_global_rpm(rpm: int) -> None:
    """运行时调整 RPM（需加锁重建）"""
    global _global_limiter
    with _limiter_lock:
        _global_limiter = RPMLimiter(rpm)


def is_retryable_llm_error(error: Exception) -> bool:
    """Return whether an LLM request error is eligible for a bounded retry."""
    error_str = str(error)
    return (
        "429" in error_str
        or "RateLimit" in error_str
        or "rate_limit" in error_str.lower()
        or "503" in error_str
        or "502" in error_str
        or "504" in error_str
    )