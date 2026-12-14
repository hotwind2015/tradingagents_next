#!/usr/bin/env python3
"""Bridge prompts between OpenCode sessions through the local server API.

This is a thin wrapper around ``opencode api``. It does not create a second
agent or a plugin; it uses the running OpenCode service so two sessions can
hand off test findings and fixes explicitly.

Commands:
  send    Send raw text to another session.
  wait    Wait until a session becomes idle.
  read    Print the latest assistant message text.
  issue   Format and send a structured test issue.
  fixed   Format and send a structured fix reply.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any


def _opencode() -> str:
    exe = shutil.which("opencode")
    if not exe:
        raise SystemExit("opencode executable not found on PATH")
    return exe


def _api(args: list[str]) -> str:
    proc = subprocess.run(
        [_opencode(), "api", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise SystemExit(
            "opencode api failed:\n"
            + (proc.stderr or proc.stdout or "unknown error").strip()
        )
    return proc.stdout


def send(
    session: str,
    text: str,
    *,
    resume: bool = True,
    wait: bool = False,
) -> None:
    body = json.dumps({"text": text, "resume": resume}, ensure_ascii=False)
    _api(["post", f"/api/session/{session}/prompt", "--data", body])
    if wait:
        wait_session(session)


def wait_session(session: str) -> None:
    _api(["post", f"/api/experimental/session/{session}/wait"])


def latest_assistant_text(session: str) -> str:
    raw = _api(
        [
            "get",
            f"/api/session/{session}/message",
            "--param",
            "limit=10",
            "--param",
            "order=desc",
        ]
    )
    payload: Any = json.loads(raw)
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return ""
    for message in items:
        if not isinstance(message, dict) or message.get("type") != "assistant":
            continue
        parts = message.get("content")
        if isinstance(parts, list):
            texts = [
                str(part.get("text") or "")
                for part in parts
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            text = "\n".join(text for text in texts if text).strip()
            if text:
                return text
        text = str(message.get("text") or "").strip()
        if text:
            return text
    return ""


def _handoff_id(value: str | None) -> str:
    return value or datetime.now().strftime("ho-%Y%m%d-%H%M%S")


def _bug_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(
        path
        for path in directory.iterdir()
        if path.is_file()
        and path.suffix.lower() in {".yaml", ".yml"}
        and path.name not in {"BUG-TEMPLATE.yaml", "BUG-TEMPLATE.yml"}
    )


def _load_bug(path: Path) -> dict[str, Any]:
    import yaml

    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _bug_message(
    path: Path,
    bug: dict[str, Any],
    from_session: str | None = None,
) -> str:
    evidence = bug.get("evidence") if isinstance(bug.get("evidence"), dict) else {}
    details = bug.get("details") if isinstance(bug.get("details"), dict) else {}
    bug_id = str(bug.get("id") or path.stem)
    run_id = str(bug.get("run_id") or details.get("run_id") or "unknown")
    severity = str(bug.get("severity") or "fixable")
    symptom = str(
        bug.get("title")
        or bug.get("summary")
        or bug.get("symptom")
        or "bug report"
    ).strip()
    expected = str(
        bug.get("expected")
        or details.get("expected")
        or ""
    ).strip()
    log_path = str(evidence.get("log") or bug.get("log") or "")
    lines = [
        "[TEST_ISSUE]",
        f"handoff_id: ho-watch-{datetime.now().strftime('%Y%m%d-%H%M%S')}",
        f"bug_id: {bug_id}",
        f"run_id: {run_id}",
        f"severity: {severity}",
        f"bug_file: {path.as_posix()}",
    ]
    if from_session:
        lines.append(f"from_session: {from_session}")
    if log_path:
        lines.append(f"log: {log_path}")
    lines.extend(["", f"symptom: {symptom}"])
    if expected:
        lines.append(f"expected: {expected}")
    lines.extend(
        [
            "",
            "A bug YAML was created or updated in the test report directory.",
            "Please triage it and reply with [PROGRAM_FIXED] when done.",
        ]
    )
    return "\n".join(lines)


def _load_state(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"sent_ids": [], "files": {}}
    if not isinstance(payload, dict):
        return {"sent_ids": [], "files": {}}
    payload.setdefault("sent_ids", [])
    payload.setdefault("files", {})
    return payload


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def watch_bugs(args: argparse.Namespace) -> int:
    directory = Path(args.dir)
    state_path = (
        Path(args.state_file)
        if args.state_file
        else Path("runs") / "_test_bridge" / f"bug_watch_{directory.name}.json"
    )
    state = _load_state(state_path)
    sent_ids = {str(item) for item in state.get("sent_ids") or []}
    files = dict(state.get("files") or {})

    # ``--skip-existing`` is an initial-scan guard. With ``--once`` every
    # invocation is a new process, so derive "first scan" from the state file
    # instead of the loop position; otherwise new bug files would be marked as
    # handled without ever being forwarded.
    first_scan = not state_path.exists()
    while True:
        for path in _bug_files(directory):
            signature = f"{path.stat().st_mtime_ns}:{path.stat().st_size}"
            if files.get(str(path)) == signature:
                continue
            files[str(path)] = signature
            try:
                bug = _load_bug(path)
            except Exception as exc:
                print(f"skip unreadable bug {path}: {exc}", file=sys.stderr)
                continue
            bug_id = str(bug.get("id") or path.stem)
            status = str(bug.get("status") or "open").lower()
            if status in {"fixed", "wontfix", "closed", "passed"}:
                sent_ids.add(bug_id)
                continue
            if first_scan and args.skip_existing:
                sent_ids.add(bug_id)
                continue
            if bug_id in sent_ids:
                continue
            message = _bug_message(path, bug, args.from_session)
            if args.dry_run:
                print(message)
                print("---")
            else:
                send(args.to, message, wait=False)
                print(f"sent bug {bug_id} from {path}", flush=True)
            sent_ids.add(bug_id)

        state["sent_ids"] = sorted(sent_ids)
        state["files"] = files
        _save_state(state_path, state)
        if args.once:
            return 0
        first_scan = False
        time.sleep(max(1, args.interval))



def issue_message(args: argparse.Namespace) -> str:
    lines = [
        "[TEST_ISSUE]",
        f"handoff_id: {_handoff_id(args.handoff_id)}",
        f"from_session: {args.from_session or 'unknown'}",
        f"run_id: {args.run_id or 'unknown'}",
        f"severity: {args.severity}",
        f"log: {args.log or 'unknown'}",
        f"report: {args.report or 'unknown'}",
        "",
        f"symptom: {args.summary}",
    ]
    if args.expected:
        lines.append(f"expected: {args.expected}")
    if args.extra:
        lines.append(f"extra: {args.extra}")
    lines.extend(
        [
            "",
            "Please fix the program-side issue, run the targeted tests, and reply with [PROGRAM_FIXED].",
            "Do not modify the run outputs directly; use the existing validation/adjust/resume flow.",
        ]
    )
    return "\n".join(lines)


def fixed_message(args: argparse.Namespace) -> str:
    lines = [
        "[PROGRAM_FIXED]",
        f"handoff_id: {_handoff_id(args.handoff_id)}",
        f"from_session: {args.from_session or 'unknown'}",
        "",
        f"summary: {args.summary}",
    ]
    if args.changed_files:
        lines.append(f"changed_files: {args.changed_files}")
    if args.verification:
        lines.append(f"verification: {args.verification}")
    if args.next:
        lines.append(f"next: {args.next}")
    lines.extend(
        [
            "",
            "Program-side changes are in place. Please resume the test and reply with the next issue or [TEST_PASSED].",
        ]
    )
    return "\n".join(lines)


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--to", required=True, help="Target session ID (ses_...)")
    parser.add_argument("--from-session", help="Sender session ID for the record")
    parser.add_argument("--handoff-id", help="Reuse a handoff ID across replies")
    parser.add_argument(
        "--wait",
        action="store_true",
        help="Block until the target session is idle (avoid on both sides of a handoff)",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_send = sub.add_parser("send", help="Send raw text")
    _add_common(p_send)
    text_group = p_send.add_mutually_exclusive_group(required=True)
    text_group.add_argument("--text")
    text_group.add_argument("--text-file", help="Read message text from a UTF-8 file")
    p_send.add_argument("--no-resume", action="store_true")

    p_wait = sub.add_parser("wait", help="Wait for a session to become idle")
    p_wait.add_argument("--session", required=True)

    p_read = sub.add_parser("read", help="Read the latest assistant message")
    p_read.add_argument("--session", required=True)

    p_issue = sub.add_parser("issue", help="Send a structured test issue")
    _add_common(p_issue)
    p_issue.add_argument("--run-id")
    p_issue.add_argument("--log")
    p_issue.add_argument("--report")
    p_issue.add_argument("--summary", required=True)
    p_issue.add_argument("--expected")
    p_issue.add_argument("--extra")
    p_issue.add_argument(
        "--severity",
        choices=["blocker", "fixable", "question"],
        default="fixable",
    )

    p_fixed = sub.add_parser("fixed", help="Send a structured fix reply")
    _add_common(p_fixed)
    p_fixed.add_argument("--summary", required=True)
    p_fixed.add_argument("--changed-files")
    p_fixed.add_argument("--verification")
    p_fixed.add_argument("--next")

    p_watch = sub.add_parser(
        "watch-bugs",
        help="Watch a bug YAML directory and notify a session about new bugs",
    )
    p_watch.add_argument("--to", required=True, help="Program session ID")
    p_watch.add_argument("--from-session", help="Test session ID for the record")
    p_watch.add_argument("--dir", required=True, help="Bug YAML directory")
    p_watch.add_argument("--interval", type=int, default=5)
    p_watch.add_argument("--state-file")
    p_watch.add_argument("--skip-existing", action="store_true")
    p_watch.add_argument("--once", action="store_true")
    p_watch.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "send":
        text = args.text
        if text is None:
            text = Path(args.text_file).read_text(encoding="utf-8")
        send(
            args.to,
            text,
            resume=not args.no_resume,
            wait=args.wait,
        )
    elif args.command == "wait":
        wait_session(args.session)
    elif args.command == "read":
        text = latest_assistant_text(args.session)
        if text:
            print(text)
    elif args.command == "issue":
        send(
            args.to,
            issue_message(args),
            wait=args.wait,
        )
    elif args.command == "fixed":
        send(
            args.to,
            fixed_message(args),
            wait=args.wait,
        )
    elif args.command == "watch-bugs":
        return watch_bugs(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
