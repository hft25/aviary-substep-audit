"""Audit one JSONL episode of shared-world simulation events."""

import argparse
import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

LIMIT = 20


@dataclass
class Report:
    steps: int = 0
    updates: int = 0
    advances: int = 0
    issues: int = 0
    details: list[dict] = field(default_factory=list)

    def flag(self, code: str, **location: int | list[int]) -> None:
        self.issues += 1
        if len(self.details) < LIMIT:
            self.details.append(dict(code=code, **location))


def unique_object(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def record(line: str, number: int, fields: set[str]) -> dict:
    try:
        data = json.loads(line, object_pairs_hook=unique_object)
    except ValueError as exc:
        raise ValueError(f"line {number}: {exc}") from exc
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError(f"line {number}: expected keys {sorted(fields)}")
    return data


def check_step(report: Report, row: dict, drones: int, expected: int) -> None:
    step, events = row["step"], row["events"]
    line = report.steps + 1
    if type(step) is not int or step < 1 or not isinstance(events, list):
        raise ValueError(f"line {line}: expected a positive step and an events array")
    if step != report.steps:
        report.flag("step_order", line=line, step=step, expected=report.steps)

    seen: set[int] = set()
    closed = 0
    for index, event in enumerate(events, 1):
        if event == "advance":
            # 推进是硬边界。上一子步的缺席不能由下一子步的重复提交补齐。
            if len(seen) < drones:
                absent = (i for i in range(drones) if i not in seen)
                report.flag("early_advance", line=line, step=step, substep=closed + 1,
                            event=index, missing_count=drones - len(seen),
                            missing=list(islice(absent, LIMIT)))
            seen.clear()
            closed += 1
            continue
        if type(event) is not int:
            raise ValueError(f"line {line}, event {index}: expected integer or advance")
        report.updates += 1
        # 只记录范围内的唯一机号，允许变更遍历顺序。
        if not 0 <= event < drones or event in seen:
            code = "duplicate" if event in seen else "unknown"
            report.flag(code, line=line, step=step, substep=closed + 1,
                        event=index, drone=event)
        else:
            seen.add(event)

    report.advances += closed
    if events and events[-1] != "advance":
        report.flag("unclosed", line=line, step=step, substep=closed + 1)
    if closed != expected:
        report.flag("advance_count", line=line, step=step, actual=closed, expected=expected)


def audit(lines: Iterable[str]) -> dict:
    """Read one header and one line per control step. Keep only bounded diagnostics."""
    iterator = iter(lines)
    config = record(next(iterator, ""), 1, {"drones", "pyb_hz", "ctrl_hz", "steps"})
    if any(type(v) is not int or v <= 0 for v in config.values()):
        raise ValueError("line 1: all header values must be positive integers")
    expected, remainder = divmod(config["pyb_hz"], config["ctrl_hz"])
    if remainder:
        raise ValueError("line 1: pyb_hz must be divisible by ctrl_hz")

    report = Report()
    for line in iterator:
        report.steps += 1
        row = record(line, report.steps + 1, {"step", "events"})
        check_step(report, row, config["drones"], expected)
    # 整行截断可能留下合法 JSON，仍需与预定拍数核对。
    if report.steps != config["steps"]:
        report.flag("step_count", actual=report.steps, expected=config["steps"])
    return dict(substeps_per_step=expected, **vars(report))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="UTF-8 JSONL episode")
    args = parser.parse_args()
    try:
        with args.trace.open(encoding="utf-8-sig") as stream:
            result = audit(stream)
    except (OSError, ValueError) as exc:
        print(f"invalid trace: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return int(result["issues"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
