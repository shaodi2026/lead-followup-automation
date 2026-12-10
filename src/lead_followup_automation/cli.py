"""Command-line interface (v2).

Usage:
    python -m lead_followup_automation dedupe leads.csv [--fuzzy]
    python -m lead_followup_automation sla leads.csv [--now 2026-12-10T12:00:00]
    python -m lead_followup_automation intent "有兴趣，约个时间聊聊"
    python -m lead_followup_automation intent --file replies.txt
    python -m lead_followup_automation ics leads.csv --out followups.ics [--today 2026-12-10]
    python -m lead_followup_automation score leads.csv
    python -m lead_followup_automation forecast leads.csv
    python -m lead_followup_automation import-crm crm_export.csv

User errors (missing file, bad date, unknown timezone, ...) print a
Chinese message to stderr and exit with code 2. Successful runs print
their report to stdout and exit 0. CSV inputs accept either the
canonical columns or common CRM aliases (auto-detected).
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from . import __version__
from .cadence import Cadence
from .crm_import import import_crm_csv_text
from .forecast import forecast_pipeline
from .fuzzy_dedupe import audit_report, fuzzy_deduplicate
from .ics_export import events_from_sends, write_ics
from .intent import classify_intent, explain, intent_counts
from .leads import Lead, deduplicate
from .scoring import score_all
from .sla import SLAConfig, check_sla
from .timezone_windows import schedule_sends


class _Parser(argparse.ArgumentParser):
    """ArgumentParser that reports usage errors in Chinese, exit code 2."""

    def error(self, message: str) -> None:  # noqa: D102 - argparse hook
        self.print_usage(sys.stderr)
        print(f"错误：参数有误（{message}）。可用 --help 查看用法。", file=sys.stderr)
        raise SystemExit(2)


def _fail(message: str) -> int:
    print(f"错误：{message}", file=sys.stderr)
    return 2


def _load_leads(path: str) -> list[Lead]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"找不到文件：{path}")
    if p.suffix.lower() != ".csv":
        raise ValueError(f"仅支持 .csv 文件：{path}")
    text = p.read_text(encoding="utf-8-sig")
    leads, _report = import_crm_csv_text(text)
    if not leads:
        raise ValueError(f"文件中没有可导入的线索：{path}")
    return leads


def _parse_now(raw: str | None) -> datetime:
    if raw is None:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"时间格式应为 ISO 8601（如 2026-12-10T12:00:00），收到：{raw}")
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _parse_date(raw: str | None) -> date:
    if raw is None:
        return date.today()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"日期格式应为 YYYY-MM-DD，收到：{raw}")


def _cmd_dedupe(args: argparse.Namespace) -> int:
    leads = _load_leads(args.input)
    score_all(leads)
    if args.fuzzy:
        merged, audits = fuzzy_deduplicate(leads)
        print(f"模糊去重：输入 {len(leads)} 条，合并后 {len(merged)} 条")
        print(audit_report(audits))
        result = merged
    else:
        unique, dupes = deduplicate(leads)
        print(f"精确去重：输入 {len(leads)} 条，唯一 {len(unique)} 条，重复 {len(dupes)} 条")
        for d in dupes:
            print(f"  重复：{d.lead_id} {d.name} <{d.email}> {d.phone}")
        result = unique
    if args.out:
        lines = ["lead_id,name,company,email,phone,score,grade"]
        for lead in sorted(result, key=lambda l: -l.score):
            lines.append(f"{lead.lead_id},{lead.name},{lead.company},{lead.email},"
                         f"{lead.phone},{lead.score},{lead.grade}")
        Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"已写入：{args.out}")
    return 0


def _cmd_sla(args: argparse.Namespace) -> int:
    leads = _load_leads(args.input)
    score_all(leads)
    config = SLAConfig(business_hours_only=args.business_hours)
    report = check_sla(leads, _parse_now(args.now), config)
    print(report.summary())
    return 0


def _cmd_intent(args: argparse.Namespace) -> int:
    texts: list[str] = []
    if args.file:
        p = Path(args.file)
        if not p.exists():
            raise FileNotFoundError(f"找不到文件：{args.file}")
        texts = [line.strip() for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not texts:
            raise ValueError(f"文件中没有可分类的文本：{args.file}")
    elif args.text:
        texts = [" ".join(args.text)]
    else:
        raise ValueError("请提供要分类的回复文本，或用 --file 指定文本文件")
    results = [classify_intent(t) for t in texts]
    if len(texts) == 1:
        print(explain(texts[0]))
    else:
        for text, result in zip(texts, results):
            print(f"{result.intent} ({result.label_cn}, 置信度 {result.confidence})：{text}")
        print(f"汇总：{intent_counts(results)}")
    return 0


def _cmd_ics(args: argparse.Namespace) -> int:
    leads = _load_leads(args.input)
    today = _parse_date(args.today)
    sends = schedule_sends(leads, Cadence(), today=today)
    events = events_from_sends(sends, {l.lead_id: l for l in leads})
    write_ics(args.out, events)
    print(f"已生成日历：{args.out}（{len(events)} 个跟进事件，截止 {today}）")
    for s in sends[:10]:
        print(f"  {s.summary()}")
    if len(sends) > 10:
        print(f"  ……其余 {len(sends) - 10} 个事件见日历文件")
    return 0


def _cmd_score(args: argparse.Namespace) -> int:
    leads = _load_leads(args.input)
    unique, _dupes = deduplicate(leads)
    score_all(unique)
    for lead in sorted(unique, key=lambda l: -l.score):
        print(f"{lead.lead_id} {lead.name} ({lead.company}): score={lead.score} grade={lead.grade}")
    return 0


def _cmd_forecast(args: argparse.Namespace) -> int:
    leads = _load_leads(args.input)
    score_all(leads)
    print(forecast_pipeline(leads).summary())
    return 0


def _cmd_import_crm(args: argparse.Namespace) -> int:
    p = Path(args.input)
    if not p.exists():
        raise FileNotFoundError(f"找不到文件：{args.input}")
    leads, report = import_crm_csv_text(p.read_text(encoding="utf-8-sig"))
    print(report.summary())
    print(f"导入线索：{len(leads)} 条")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="lead-followup-automation",
                     description="线索跟进自动化：去重、评分、SLA、意图分类、时区排期、ICS 导出")
    parser.add_argument("--version", action="version",
                        version=f"lead-followup-automation {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_dedupe = sub.add_parser("dedupe", help="去重合并（默认精确去重，--fuzzy 模糊合并）")
    p_dedupe.add_argument("input", help="线索 CSV 文件")
    p_dedupe.add_argument("--fuzzy", action="store_true", help="启用模糊去重与合并")
    p_dedupe.add_argument("--out", help="将结果写入该 CSV 文件")
    p_dedupe.set_defaults(func=_cmd_dedupe)

    p_sla = sub.add_parser("sla", help="首响 SLA 违规检测")
    p_sla.add_argument("input", help="线索 CSV 文件")
    p_sla.add_argument("--now", help="判定时刻（ISO 8601），默认当前时间")
    p_sla.add_argument("--business-hours", action="store_true", help="仅按工作时间计 SLA 时钟")
    p_sla.set_defaults(func=_cmd_sla)

    p_intent = sub.add_parser("intent", help="回复意图分类（规则式，中英双语）")
    p_intent.add_argument("text", nargs="*", help="要分类的回复文本")
    p_intent.add_argument("--file", help="每行一条回复的文本文件")
    p_intent.set_defaults(func=_cmd_intent)

    p_ics = sub.add_parser("ics", help="导出跟进日历（ICS）")
    p_ics.add_argument("input", help="线索 CSV 文件")
    p_ics.add_argument("--out", required=True, help="输出的 .ics 文件路径")
    p_ics.add_argument("--today", help="仅导出该日期（含）之前到期的任务，格式 YYYY-MM-DD")
    p_ics.set_defaults(func=_cmd_ics)

    p_score = sub.add_parser("score", help="去重后评分分级")
    p_score.add_argument("input", help="线索 CSV 文件")
    p_score.set_defaults(func=_cmd_score)

    p_forecast = sub.add_parser("forecast", help="管道价值预测（估算）")
    p_forecast.add_argument("input", help="线索 CSV 文件")
    p_forecast.set_defaults(func=_cmd_forecast)

    p_crm = sub.add_parser("import-crm", help="CRM 导出字段映射导入报告")
    p_crm.add_argument("input", help="CRM 导出的 CSV 文件")
    p_crm.set_defaults(func=_cmd_import_crm)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_usage(sys.stderr)
        print("错误：请指定子命令（dedupe / sla / intent / ics / score / forecast / import-crm）。",
              file=sys.stderr)
        return 2
    try:
        return args.func(args)
    except FileNotFoundError as exc:
        return _fail(str(exc))
    except ValueError as exc:
        return _fail(str(exc))
    except OSError as exc:
        return _fail(f"文件操作失败：{exc}")


if __name__ == "__main__":
    raise SystemExit(main())
