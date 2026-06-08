"""Command line interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable, Optional

from .analysis import analyze_records
from .config import load_config
from .errors import LedgerError
from .io import read_records
from .report import render_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prompt-cache-ledger",
        description="离线分析 LLM prompt/response/cache 日志，生成缓存、成本和 CI 门禁报告。",
    )
    parser.add_argument("--version", action="store_true", help="显示版本号并退出")
    subparsers = parser.add_subparsers(dest="command")

    analyze = subparsers.add_parser("analyze", help="分析 JSONL/CSV 日志")
    analyze.add_argument("input", help="输入日志文件，支持 .jsonl 或 .csv")
    analyze.add_argument("--config", help="JSON 配置文件")
    analyze.add_argument(
        "--format",
        choices=("markdown", "json", "junit"),
        default="markdown",
        help="输出格式，默认 markdown",
    )
    analyze.add_argument("--output", help="输出文件；不传则写入 stdout")
    analyze.add_argument(
        "--fail-on-budget",
        action="store_true",
        help="预算门禁失败时返回退出码 2",
    )
    analyze.add_argument(
        "--quiet",
        action="store_true",
        help="写文件时不向 stderr 打印摘要",
    )

    validate = subparsers.add_parser("validate-config", help="校验配置文件")
    validate.add_argument("config", help="JSON 配置文件")
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.version:
        from . import __version__

        print(__version__)
        return 0
    if args.command is None:
        parser.print_help()
        return 0

    try:
        if args.command == "validate-config":
            load_config(args.config)
            print("配置校验通过")
            return 0
        if args.command == "analyze":
            return _run_analyze(args)
    except LedgerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


def _run_analyze(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    records = list(read_records(args.input))
    result = analyze_records(records, config)
    rendered = render_report(result, args.format)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
        if not args.quiet:
            print(
                f"写入 {output_path}，请求 {len(result.records)} 条，"
                f"cache hit rate {result.cache_hit_rate:.2%}",
                file=sys.stderr,
            )
    else:
        print(rendered, end="")
    if args.fail_on_budget and result.budgets_failed:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
