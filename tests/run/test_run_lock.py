"""run 目录进程锁测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.run import run_lock
from tradingagents.run.run_lock import (
    LOCK_INFO_FILENAME,
    LOCK_FILENAME,
    RunLock,
    RunLockedError,
    read_lock_holder,
)


def test_acquire_creates_lock_and_release_cleans_info(tmp_path: Path):
    run_dir = tmp_path / "run-1"
    lock = RunLock(run_dir, create=True)

    lock.acquire()

    assert lock.acquired
    assert (run_dir / LOCK_FILENAME).exists()
    holder = read_lock_holder(run_dir)
    assert holder["pid"] > 0
    assert holder["command"]

    lock.release()

    assert not lock.acquired
    assert not (run_dir / LOCK_INFO_FILENAME).exists()
    assert (run_dir / LOCK_FILENAME).exists()


def test_second_acquisition_is_blocked_with_holder(tmp_path: Path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    first = RunLock(run_dir).acquire()

    try:
        with pytest.raises(RunLockedError) as excinfo:
            RunLock(run_dir).acquire()
        assert "pid=" in excinfo.value.describe_holder()
        assert excinfo.value.run_id == "run-1"
    finally:
        first.release()


def test_lock_can_be_reacquired_after_release(tmp_path: Path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()

    RunLock(run_dir).acquire().release()
    second = RunLock(run_dir).acquire()
    assert second.acquired
    second.release()


def test_non_creating_lock_requires_existing_run_dir(tmp_path: Path):
    run_dir = tmp_path / "missing"

    with pytest.raises(FileNotFoundError):
        RunLock(run_dir).acquire()

    assert not run_dir.exists()


def test_stale_info_file_does_not_block_acquisition(tmp_path: Path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    (run_dir / LOCK_INFO_FILENAME).write_text(
        json.dumps({"pid": 999999, "started_at": "2020-01-01T00:00:00"}),
        encoding="utf-8",
    )

    lock = RunLock(run_dir).acquire()

    assert lock.acquired
    lock.release()
