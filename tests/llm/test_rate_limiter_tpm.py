"""共享 LLM 限流器的 TPM 计数测试。"""

from __future__ import annotations

import pytest

from tradingagents.llm import rate_limiter


class _FakeClock:
    def __init__(self) -> None:
        self.now = 10.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture()
def fake_clock(monkeypatch):
    clock = _FakeClock()
    monkeypatch.setattr(rate_limiter.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(rate_limiter.time, "sleep", clock.sleep)
    return clock


def test_try_acquire_respects_tpm(fake_clock):
    limiter = rate_limiter.RPMLimiter(rpm=6000, tpm=100)

    assert limiter.try_acquire(80) is True

    fake_clock.now = 11.0
    assert limiter.try_acquire(30) is False

    fake_clock.now = 71.0
    assert limiter.try_acquire(30) is True


def test_wait_blocks_until_token_window_frees(fake_clock):
    limiter = rate_limiter.RPMLimiter(rpm=6000, tpm=100)

    limiter.wait(80)
    fake_clock.now = 12.0

    limiter.wait(30)

    assert fake_clock.now >= 70.0
    assert limiter._used_tokens() == 30


def test_shared_limiter_keeps_first_tpm(caplog):
    rate_limiter._limiters.clear()

    first = rate_limiter.get_limiter("shared", 30, 100_000)
    second = rate_limiter.get_limiter("shared", 30, 200_000)

    assert first is second
    assert second.tpm == 100_000
    assert "tpm=200000" in caplog.text  # i18n 文案含具体 TPM 值，与语言无关
    rate_limiter._limiters.clear()


def test_oversized_request_is_capped_and_warned(fake_clock, caplog):
    limiter = rate_limiter.RPMLimiter(rpm=6000, tpm=100)

    limiter.wait(150)

    assert limiter._used_tokens() == 100
    assert "TPM=100" in caplog.text  # i18n 文案含具体 TPM 值，与语言无关
