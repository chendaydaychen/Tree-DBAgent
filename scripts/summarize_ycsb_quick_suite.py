#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean


METRIC_RE = re.compile(r"^\[(?P<metric>[^\]]+)\],\s*(?P<name>[^,]+),\s*(?P<value>.*)$")


def number(value: str | None) -> float:
    if value is None:
        return math.nan
    try:
        return float(value.strip())
    except ValueError:
        return math.nan


def parse_output(path: Path) -> dict[tuple[str, str], str]:
    metrics: dict[tuple[str, str], str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = METRIC_RE.match(line.strip())
        if match:
            metrics[(match.group("metric"), match.group("name"))] = match.group("value").strip()
    return metrics


def parse_run(row: dict[str, str]) -> dict[str, object]:
    path = Path(row["run_output"])
    parsed: dict[str, object] = dict(row)
    if not path.exists():
        parsed.update({"throughput_ops": math.nan, "success_pct": math.nan, "success_tps": math.nan, "p95_ms": math.nan, "failures": "missing_output"})
        return parsed

    metrics = parse_output(path)
    throughput = number(metrics.get(("OVERALL", "Throughput(ops/sec)")))
    parsed["throughput_ops"] = throughput

    if row["family"] == "native":
        read_ops = number(metrics.get(("READ", "Operations")))
        update_ops = number(metrics.get(("UPDATE", "Operations")))
        read_p95 = number(metrics.get(("READ", "95thPercentileLatency(us)"))) / 1000.0
        update_p95 = number(metrics.get(("UPDATE", "95thPercentileLatency(us)"))) / 1000.0
        parsed["success_pct"] = 100.0
        parsed["success_tps"] = throughput
        parsed["p95_ms"] = max(value for value in [read_p95, update_p95] if not math.isnan(value))
        parsed["read_ops"] = read_ops
        parsed["update_ops"] = update_ops
        parsed["failures"] = ""
        return parsed

    task_metric = row["task_metric"]
    attempt_metric = row["attempt_metric"]
    task_ops = number(metrics.get((task_metric, "Operations")))
    task_ok = number(metrics.get((task_metric, "Return=OK")))
    attempt_ops = number(metrics.get((attempt_metric, "Operations")))
    p95_ms = number(metrics.get((task_metric, "95thPercentileLatency(us)"))) / 1000.0
    success_pct = 100.0 * task_ok / task_ops if task_ops else math.nan
    success_tps = throughput * task_ok / task_ops if task_ops else math.nan
    failures = []
    for (metric, name), value in sorted(metrics.items()):
        if metric == task_metric and name.startswith("Return=") and name != "Return=OK":
            failures.append(f"{name.removeprefix('Return=')}:{value}")

    parsed["task_ops"] = task_ops
    parsed["task_ok"] = task_ok
    parsed["attempt_ops"] = attempt_ops
    parsed["attempt_per_task"] = attempt_ops / task_ops if task_ops else math.nan
    parsed["success_pct"] = success_pct
    parsed["success_tps"] = success_tps
    parsed["p95_ms"] = p95_ms
    parsed["failures"] = "; ".join(failures)
    return parsed


def fmt(value: object) -> str:
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        return f"{value:.6g}"
    return str(value)


def write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: fmt(row.get(field, "")) for field in fields})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result-dir", required=True)
    args = parser.parse_args()
    result_dir = Path(args.result_dir)

    manifest = list(csv.DictReader((result_dir / "manifest.csv").open(encoding="utf-8-sig", newline="")))
    run_rows = [parse_run(row) for row in manifest]
    run_fields = list(manifest[0].keys()) + [
        "throughput_ops",
        "task_ops",
        "task_ok",
        "attempt_ops",
        "attempt_per_task",
        "success_pct",
        "success_tps",
        "p95_ms",
        "read_ops",
        "update_ops",
        "failures",
    ]
    write_csv(result_dir / "runs.csv", run_rows, run_fields)

    grouped: dict[tuple[str, str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in run_rows:
        grouped[(row["case"], row["family"], row["scenario"], row["mode"])].append(row)

    summary_rows = []
    for (case, family, scenario, mode), rows in sorted(grouped.items()):
        summary_rows.append(
            {
                "case": case,
                "family": family,
                "scenario": scenario,
                "mode": mode,
                "reps": len(rows),
                "avg_throughput_ops": mean(float(row["throughput_ops"]) for row in rows),
                "avg_success_pct": mean(float(row["success_pct"]) for row in rows),
                "avg_success_tps": mean(float(row["success_tps"]) for row in rows),
                "avg_attempt_per_task": mean(float(row.get("attempt_per_task", math.nan)) for row in rows if str(row.get("attempt_per_task", "")) != "nan") if any(str(row.get("attempt_per_task", "")) != "nan" for row in rows) else math.nan,
                "avg_p95_ms": mean(float(row["p95_ms"]) for row in rows),
                "failures": " | ".join(f"rep{row['rep']}:{row.get('failures','') or 'none'}" for row in rows),
            }
        )

    summary_fields = [
        "case",
        "family",
        "scenario",
        "mode",
        "reps",
        "avg_throughput_ops",
        "avg_success_pct",
        "avg_success_tps",
        "avg_attempt_per_task",
        "avg_p95_ms",
        "failures",
    ]
    write_csv(result_dir / "summary.csv", summary_rows, summary_fields)
    print(f"Wrote {result_dir / 'summary.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
