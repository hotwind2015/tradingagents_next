"""报告文件落盘与审核元数据输出。"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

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
    """将 PM 审核结果写入 ``outputs/report_review.json``。"""
    output_dir = Path(run_dir) / "outputs"
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "report_review.json"
    path.write_text(
        json.dumps(review, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return str(path)
