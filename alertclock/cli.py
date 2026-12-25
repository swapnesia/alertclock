"""Command-line interface and trace output; no network or receiver integrations."""
import argparse
from datetime import datetime, timezone
import json
import re
import sys

from . import __version__
from .config import InputError, LABEL, load


def instant(value):
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)", value, re.ASCII):
        raise InputError("--at: expected YYYY-MM-DDTHH:MM:SS with Z or an explicit ±HH:MM offset")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise InputError("--at: invalid calendar date, time or offset") from None


def explain(config, labels, at):
    root, named, ignored = config
    trace, selected = [], []

    def walk(route):
        failed = [k for k, op, val in route.matchers
                  if (labels.get(k, "") == val) != (op == "=")]
        trace.append({"route": route.path, "label_match": not failed, "failed_labels": failed})
        if failed:
            return False
        any_child = False
        for i, child in enumerate(route.children):
            child_step = len(trace)
            if walk(child):
                any_child = True
                if not child.carry_on:
                    remaining = len(route.children) - i - 1
                    if remaining:
                        trace[child_step]["skipped_siblings"] = remaining
                    break
        if not any_child:
            checks = {name: [w.evaluate(at) for w in named[name]] for name in (*route.active, *route.mute)}
            matched = {name for name, rows in checks.items() if any(r["matched"] for r in rows)}
            muted = [name for name in route.mute if name in matched]
            active = [name for name in route.active if name in matched]
            inactive = bool(route.active and not active)
            status = "muted" if muted else "inactive" if inactive else "eligible"
            selected.append({"route": route.path, "receiver": route.receiver, "status": status,
                             "active_required": list(route.active), "active_matched": active,
                             "mute_matched": muted, "outside_active": inactive, "windows": checks})
        return True

    walk(root)
    return {"schema_version": 1, "baseline": "alertmanager-v0.28.1/subset",
            "at_utc": at.isoformat(), "scope": "route and time gates only; not notification delivery",
            "ignored_sections_or_fields": ignored, "trace": trace, "selected": selected}


def show(report):
    def write(line):
        try:
            print(line)
        except UnicodeEncodeError:
            encoding = sys.stdout.encoding
            print(line.encode(encoding, "backslashreplace").decode(encoding))

    write(f"AlertClock | {report['at_utc']} | route eligibility only")
    for step in report["trace"]:
        failed = ", ".join(step["failed_labels"])
        reason = f"skip (label: {failed})" if failed else "labels matched"
        count = step.get("skipped_siblings", 0)
        if count:
            reason += f"; continue: false, skipped {count} later sibling" + ("s" if count != 1 else "")
        write(f"  {step['route']}: {reason}")
    for row in report["selected"]:
        write(f"{row['status'].upper():8} {row['receiver']}  @ {row['route']}")
        for name, windows in row["windows"].items():
            for w in windows:
                mark = "matches" if w["matched"] else "does not match"
                write(f"    {name}: {mark} at {w['local']} [{w['location']}]; weekday={w['weekday_ok']}, time={w['time_ok']}")
        if row["outside_active"]:
            write("    outside all required active windows: " + ", ".join(row["active_required"]))
        if row["mute_matched"]:
            write("    matched mute windows: " + ", ".join(row["mute_matched"]))
    if report["ignored_sections_or_fields"]:
        write("Not evaluated: " + ", ".join(report["ignored_sections_or_fields"]))
    write("Does not predict delivery, check silences, or contact receivers.")


def eligible_names(report):
    return {row["receiver"] for row in report["selected"] if row["status"] == "eligible"}


def compare(config, candidate, labels, at):
    reports = []
    for side, path in (("baseline", config), ("candidate", candidate)):
        try:
            reports.append(explain(load(path), labels, at))
        except (InputError, OSError, OverflowError) as exc:
            raise InputError(f"{side} config: {exc}") from None
    before, after = reports
    before_names, after_names = eligible_names(before), eligible_names(after)
    return {
        "schema_version": 1,
        "mode": "compare",
        "baseline": before["baseline"],
        "at_utc": before["at_utc"],
        "scope": "eligible receiver name sets only; not notification delivery or route paths",
        "before_eligible": sorted(before_names),
        "after_eligible": sorted(after_names),
        "gained": sorted(after_names - before_names),
        "lost": sorted(before_names - after_names),
        "changed": before_names != after_names,
        "ignored_sections_or_fields": {
            "before": before["ignored_sections_or_fields"],
            "after": after["ignored_sections_or_fields"],
        },
    }


def show_comparison(report):
    print(f"AlertClock compare | {report['at_utc']}")
    for label, key in (("Before", "before_eligible"), ("After", "after_eligible"),
                       ("Gained", "gained"), ("Lost", "lost")):
        print(f"{label}: {json.dumps(report[key], ensure_ascii=True)}")
    if not report["changed"]:
        print("Eligible receiver set unchanged.")
    for side, fields in report["ignored_sections_or_fields"].items():
        if fields:
            print(f"Not evaluated ({side}): " + ", ".join(fields))
    print("Scope: " + report["scope"] + ".")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Explain a local Alertmanager route and time windows at an exact instant.")
    parser.add_argument("config", help="local UTF-8 YAML configuration")
    parser.add_argument("--at", required=True, help="instant with offset, e.g. 2026-03-30T08:00:00Z")
    parser.add_argument("--label", action="append", default=[], metavar="NAME=VALUE", help="repeat for each alert label")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--expect-eligible", action="append", metavar="RECEIVER",
                        help="assert exact set of eligible receivers; repeat for multiple receivers")
    parser.add_argument("--expect-none", action="store_true", help="assert no route is eligible")
    parser.add_argument("--compare-to", metavar="CANDIDATE",
                        help="compare eligible receiver sets with a proposed local YAML configuration")
    parser.add_argument("--fail-on-change", action="store_true",
                        help="with --compare-to, exit 1 if the eligible receiver set changes")
    parser.add_argument("--version", action="version", version=f"alertclock {__version__}")
    args = parser.parse_args(argv)
    comparing = args.compare_to is not None
    try:
        if comparing and (args.expect_none or args.expect_eligible):
            raise InputError("--compare-to cannot be combined with --expect-none or --expect-eligible")
        if args.fail_on_change and not comparing:
            raise InputError("--fail-on-change requires --compare-to")
        if args.expect_none and args.expect_eligible:
            raise InputError("use --expect-none or --expect-eligible, not both")
        labels = {}
        for pair in args.label:
            key, sep, val = pair.partition("=")
            if not sep or not re.fullmatch(LABEL, key) or key in labels:
                raise InputError("--label requires each valid NAME=VALUE once")
            labels[key] = val
        at = instant(args.at)
        if comparing:
            report = compare(args.config, args.compare_to, labels, at)
        else:
            report = explain(load(args.config), labels, at)
    except (InputError, OSError, OverflowError) as exc:
        print(f"alertclock: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=True, indent=2))
    elif comparing:
        show_comparison(report)
    else:
        show(report)
    if args.fail_on_change and report["changed"]:
        print("alertclock: eligible receiver set changed", file=sys.stderr)
        return 1
    if args.expect_none or args.expect_eligible:
        actual = eligible_names(report)
        expected = set(args.expect_eligible or [])
        if actual != expected:
            print("alertclock: eligible receiver set differs from expectation", file=sys.stderr)
            print("  missing: " + json.dumps(sorted(expected - actual)), file=sys.stderr)
            print("  unexpected: " + json.dumps(sorted(actual - expected)), file=sys.stderr)
            return 1
    return 0
