"""报告文件落盘与审核元数据输出。"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

from tradingagents.config.languages import normalize_language

logger = logging.getLogger(__name__)


def save_report_files(
    run_dir: str | Path,
    report_md: str,
    lang: str,
    ticker: str,
    preset: str,
) -> list[str]:
    """保存 Markdown 与 HTML 最终报告，返回生成的文件路径。"""
    if not report_md.strip():
        return []

    lang = normalize_language(lang)
    output_dir = Path(run_dir) / "report"
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = Path(run_dir).name
    generated: list[str] = []

    md_file = output_dir / f"{ticker}_{preset}_{lang}_{timestamp}.md"
    md_file.write_text(report_md, encoding="utf-8")
    generated.append(str(md_file))

    try:
        import markdown
    except ImportError as exc:
        logger.warning("[REPORT][WARN] HTML generation skipped: %s", exc)
        return generated

    html_content = markdown.markdown(
        report_md, extensions=["tables", "fenced_code"]
    )
    html_template = f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
    <meta charset="utf-8">
    <title>{ticker} Analysis Report</title>
    <style>
        body {{ font-family: sans-serif; line-height: 1.6; max-width: 900px; margin: 0 auto; padding: 20px; }}
        h1, h2, h3 {{ color: #1a1a2e; }}
        table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
        pre {{ background: #f4f4f4; padding: 1rem; overflow-x: auto; }}
    </style>
</head>
<body>
{html_content}
</body>
</html>"""
    html_file = output_dir / f"{ticker}_{preset}_{lang}_{timestamp}.html"
    html_file.write_text(html_template, encoding="utf-8")
    generated.append(str(html_file))
    return generated


def write_review_metadata(
    run_dir: str | Path,
    review: dict[str, Any],
) -> str:
    """将 PM 审核结果写入 ``outputs/report_review.json`` 兼容指针。"""
    output_dir = Path(run_dir) / "outputs"
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "report_review.json"
    path.write_text(
        json.dumps(review, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return str(path)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def next_review_attempt(run_dir: str | Path) -> int:
    """Return the next immutable report review attempt number."""
    attempts_dir = Path(run_dir) / "report" / "attempts"
    if not attempts_dir.exists():
        return 1
    numbers = [
        int(child.name)
        for child in attempts_dir.iterdir()
        if child.is_dir() and child.name.isdigit()
    ]
    return max(numbers, default=0) + 1


def preserve_legacy_review(run_dir: str | Path) -> str | None:
    """Preserve a pre-attempt-history review before the first new attempt.

    Older runs stored the only review record in ``outputs/report_review.json``.
    The first finalize under the new attempt layout must not overwrite it
    without keeping a copy under ``report/attempts/000_legacy``.
    """
    root = Path(run_dir)
    output_review = root / "outputs" / "report_review.json"
    attempts_dir = root / "report" / "attempts"
    legacy_dir = attempts_dir / "000_legacy"
    if not output_review.exists() or legacy_dir.exists():
        return None
    if attempts_dir.exists() and any(
        child.is_dir() and child.name.isdigit()
        for child in attempts_dir.iterdir()
    ):
        return None

    legacy_dir.mkdir(parents=True, exist_ok=True)
    try:
        payload = json.loads(output_review.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        payload = {
            "raw": output_review.read_text(encoding="utf-8", errors="replace")
        }
    if isinstance(payload, dict):
        payload = {
            **payload,
            "legacy": True,
            "legacy_source": str(output_review),
            "note": (
                "Preserved before the report attempt-history layout was "
                "introduced."
            ),
        }
    _write_json(legacy_dir / "review.json", payload)
    for name in ("project_manager.json", "report_generator.json"):
        source = root / "outputs" / name
        if source.exists():
            shutil.copy2(source, legacy_dir / name)
    return str(legacy_dir)


def write_review_attempt(
    run_dir: str | Path,
    attempt: int,
    audit: dict[str, Any],
    draft_report: str,
    final_report: str | None = None,
    generated_files: list[str] | None = None,
) -> dict[str, Any]:
    """Persist one immutable report review attempt under ``report/attempts``."""
    attempt_dir = Path(run_dir) / "report" / "attempts" / f"{attempt:03d}"
    attempt_dir.mkdir(parents=True, exist_ok=True)

    draft_path = attempt_dir / "draft.md"
    draft_path.write_text(draft_report, encoding="utf-8")

    review_path = attempt_dir / "review.json"
    _write_json(review_path, audit)

    final_paths: list[str] = []
    if final_report is not None:
        final_path = attempt_dir / "final.md"
        final_path.write_text(final_report, encoding="utf-8")
        final_paths.append(str(final_path))
        for source in generated_files or []:
            source_path = Path(source)
            if not source_path.exists():
                continue
            if source_path.suffix.lower() in {".html", ".htm"}:
                target_path = attempt_dir / source_path.name
                shutil.copy2(source_path, target_path)
                final_paths.append(str(target_path))

    return {
        "attempt_dir": str(attempt_dir),
        "draft_path": str(draft_path),
        "review_path": str(review_path),
        "final_paths": final_paths,
    }


def update_review_history(
    run_dir: str | Path,
    entry: dict[str, Any],
    final: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write or update ``report/review_history.json`` for a run."""
    history_path = Path(run_dir) / "report" / "review_history.json"
    history_path.parent.mkdir(parents=True, exist_ok=True)

    history: dict[str, Any] = {}
    if history_path.exists():
        try:
            loaded = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                history = loaded
        except (OSError, json.JSONDecodeError):
            logger.warning("Ignoring unreadable review history: %s", history_path)

    history.setdefault("schema_version", "1")
    history.setdefault("run_id", Path(run_dir).name)
    legacy_review = Path(run_dir) / "report" / "attempts" / "000_legacy" / "review.json"
    if legacy_review.exists() and "legacy" not in history:
        legacy_entry: dict[str, Any] = {
            "review_path": str(legacy_review),
            "status": "legacy",
        }
        try:
            legacy_payload = json.loads(legacy_review.read_text(encoding="utf-8"))
            if isinstance(legacy_payload, dict):
                legacy_entry.update(
                    {
                        "verdict": legacy_payload.get("verdict"),
                        "status": legacy_payload.get("status", "legacy"),
                        "validation_status": (
                            legacy_payload.get("validation") or {}
                        ).get("status"),
                    }
                )
        except (OSError, json.JSONDecodeError):
            pass
        history["legacy"] = legacy_entry
    attempts = [
        item
        for item in history.get("attempts", [])
        if isinstance(item, dict) and item.get("attempt") != entry.get("attempt")
    ]
    attempts.append(entry)
    attempts.sort(key=lambda item: item.get("attempt", 0))
    history["attempts"] = attempts
    history["latest_review_id"] = entry.get("review_id")
    if final is not None:
        history["final"] = final

    _write_json(history_path, history)
    return history
