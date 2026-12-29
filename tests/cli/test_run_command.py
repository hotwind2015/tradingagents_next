"""run 子命令错误输出测试。"""

from __future__ import annotations

from argparse import Namespace

from tradingagents.cli.commands import run as run_module
from tradingagents.cli.main import _build_parser
from tradingagents.logging.setup import mark_error_logged
from tradingagents.utils import get_i18n, set_i18n


class FakeI18n:
    def t(self, key, **kwargs):
        if key == "cli.error":
            return "CLI error: {error}".format(**kwargs)
        return key


def _args():
    return Namespace(
        set=[],
        lang=None,
        ticker="300432",
        config=None,
        resume=None,
        plugin_dir=[],
    )


def test_run_command_rejects_ticker_with_resume(capsys):
    args = _args()
    args.resume = "20261208_091046_584eec"

    assert run_module.run_run_command(args, FakeI18n()) == 1
    captured = capsys.readouterr()
    assert "resume_ticker_conflict" in captured.err


def test_run_command_requires_ticker_without_resume(capsys):
    args = _args()
    args.ticker = None

    assert run_module.run_run_command(args, FakeI18n()) == 1
    captured = capsys.readouterr()
    assert "ticker_required" in captured.err


def test_run_command_skips_duplicate_print_for_logged_error(monkeypatch, capsys):
    class FakeOrchestrator:
        def __init__(self, **kwargs):
            pass

        def run(self):
            error = RuntimeError("already logged")
            mark_error_logged(error)
            raise error

    monkeypatch.setattr(run_module, "Orchestrator", FakeOrchestrator)

    assert run_module.run_run_command(_args(), FakeI18n()) == 1
    captured = capsys.readouterr()
    assert captured.err == ""


def test_run_command_prints_error_that_was_not_logged(monkeypatch, capsys):
    class FakeOrchestrator:
        def __init__(self, **kwargs):
            pass

        def run(self):
            raise RuntimeError("unexpected")

    monkeypatch.setattr(run_module, "Orchestrator", FakeOrchestrator)

    assert run_module.run_run_command(_args(), FakeI18n()) == 1
    captured = capsys.readouterr()
    assert "CLI error: unexpected" in captured.err


def test_run_command_releases_lock_after_success(monkeypatch, capsys):
    released = []

    class FakeOrchestrator:
        def __init__(self, **kwargs):
            pass

        def run(self):
            return "report.md"

        def release_lock(self):
            released.append(True)

    monkeypatch.setattr(run_module, "Orchestrator", FakeOrchestrator)

    assert run_module.run_run_command(_args(), FakeI18n()) == 0
    assert released == [True]


def test_run_command_releases_lock_after_failure(monkeypatch, capsys):
    released = []

    class FakeOrchestrator:
        def __init__(self, **kwargs):
            pass

        def run(self):
            raise RuntimeError("boom")

        def release_lock(self):
            released.append(True)

    monkeypatch.setattr(run_module, "Orchestrator", FakeOrchestrator)

    assert run_module.run_run_command(_args(), FakeI18n()) == 1
    assert released == [True]


def test_run_subcommand_lang_does_not_override_global_lang():
    set_i18n("zh-CN")
    parser = _build_parser(get_i18n())

    global_lang = parser.parse_args(
        ["--lang", "en-US", "run", "--ticker", "NVDA"]
    )
    assert global_lang.lang == "en-US"

    subcommand_lang = parser.parse_args(
        ["run", "--lang", "en-US", "--ticker", "NVDA"]
    )
    assert subcommand_lang.lang == "en-US"

    no_lang = parser.parse_args(["run", "--ticker", "NVDA"])
    assert no_lang.lang is None
