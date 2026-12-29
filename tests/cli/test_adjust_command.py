"""adjust 并发保护的 CLI 测试。"""

from __future__ import annotations

from argparse import Namespace
from pathlib import Path

from tradingagents.cli.commands import adjust as adjust_module
from tradingagents.run.run_lock import RunLock


class FakeI18n:
    def t(self, key, **kwargs):
        return key


def _args(run_id: str) -> Namespace:
    return Namespace(
        run_id=run_id,
        file=None,
        role="fundamentals_analyst",
        ref_id="fund-001",
        field="value",
        new_value="1.0",
        new_unit=None,
        old_text=None,
        reason="test",
        evidence_id=[],
        author="user",
        allow_unverified=False,
        dry_run=True,
    )


class FakeSettings:
    def __init__(self, runs_dir: Path):
        self.runs_dir = runs_dir


def test_adjust_refuses_when_run_is_active(tmp_path: Path, monkeypatch, capsys):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    monkeypatch.setattr(
        adjust_module, "get_env_settings", lambda: FakeSettings(tmp_path)
    )
    lock = RunLock(run_dir).acquire()
    try:
        code = adjust_module.run_adjust_command(_args("run-1"), FakeI18n())
    finally:
        lock.release()

    captured = capsys.readouterr()
    assert code == 1
    assert "run_active" in captured.err
    assert "run_active" in (run_dir / "run.log").read_text(encoding="utf-8")


def test_adjust_proceeds_when_no_run_is_active(tmp_path: Path, monkeypatch, capsys):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    monkeypatch.setattr(
        adjust_module, "get_env_settings", lambda: FakeSettings(tmp_path)
    )

    code = adjust_module.run_adjust_command(_args("run-1"), FakeI18n())

    # No role output exists, so the underlying adjustment fails with the normal error.
    captured = capsys.readouterr()
    assert code == 1
    assert "failed" in captured.err
