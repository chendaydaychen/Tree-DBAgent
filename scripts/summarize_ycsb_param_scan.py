#!/usr/bin/env python3
"""Summarize YCSB parameter-scan outputs produced by run_ycsb_param_scan.ps1."""

from __future__ import annotations

import argparse
import csv
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev


METRIC_RE = re.compile(r"^\[(?P<metric>[^\]]+)\],\s*(?P<name>[^,]+),\s*(?P<value>.*)$")


def parse_number(value: str) -> float:
    try:
        return float(value.strip())
    except ValueError:
        return math.nan


def parse_ycsb_output(path: Path, mode: str, scenario: str) -> dict[str, object]:
    metrics: dict[tuple[str, str], str] = {}
    returns: dict[str, int] = {}

    if not path.exists():
        return {
            "exists": "false",
            "throughput_ops": math.nan,
            "task_ops": 0,
            "task_ok": 0,
            "success_pct": math.nan,
            "success_tps": math.nan,
            "attempt_ops": 0,
            "attempt_per_task": math.nan,
            "task_p95_ms": math.nan,
            "failures": "missing_output",
        }

    text = path.read_text(encoding="utf-8", errors="replace")
    task_metric = f"{mode}-{scenario}-TASK"
    attempt_metric = f"{mode}-{scenario}-ATTEMPT"

    for line in text.splitlines():
        match = METRIC_RE.match(line.strip())
        if not match:
            continue
        metric = match.group("metric")
        name = match.group("name")
        value = match.group("value").strip()
        metrics[(metric, name)] = value
        if metric == task_metric and name.startswith("Return="):
            returns[name.removeprefix("Return=")] = int(parse_number(value))

    throughput = parse_number(metrics.get(("OVERALL", "Throughput(ops/sec)"), "nan"))
    task_ops = int(parse_number(metrics.get((task_metric, "Operations"), "0")))
    task_ok = returns.get("OK", 0)
    attempt_ops = int(parse_number(metrics.get((attempt_metric, "Operations"), "0")))
    task_p95_ms = parse_number(metrics.get((task_metric, "95thPercentileLatency(us)"), "nan")) / 1000.0

    success_pct = (100.0 * task_ok / task_ops) if task_ops else math.nan
    success_tps = (throughput * task_ok / task_ops) if task_ops and not math.isnan(throughput) else math.nan
    attempt_per_task = (attempt_ops / task_ops) if task_ops else math.nan
    failures = "; ".join(f"{name}:{count}" for name, count in sorted(returns.items()) if name != "OK")

    return {
        "exists": "true",
        "throughput_ops": throughput,
        "task_ops": task_ops,
        "task_ok": task_ok,
        "success_pct": success_pct,
        "success_tps": success_tps,
        "attempt_ops": attempt_ops,
        "attempt_per_task": attempt_per_task,
        "task_p95_ms": task_p95_ms,
        "failures": failures,
    }


def avg(values: list[float]) -> float:
    clean = [value for value in values if not math.isnan(value)]
    return mean(clean) if clean else math.nan


def sd(values: list[float]) -> float:
    clean = [value for value in values if not math.isnan(value)]
    return stdev(clean) if len(clean) > 1 else 0.0


def fmt(value: object) -> str:
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        return f"{value:.6g}"
    return str(value)


def write_csv(path: Path, rows: list[dict[str, object]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: fmt(row.get(key, "")) for key in fieldnames})


def write_markdown(path: Path, rows: list[dict[str, object]]) -> None:
    headers = [
        "dimension",
        "scan_value",
        "branches",
        "threadcount",
        "hotbuckets",
        "sharedreads",
        "auxreads",
        "maxretries",
        "baseline_success_tps",
        "tree_success_tps",
        "tree_over_baseline",
    ]
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("| " + " | ".join(headers) + " |\n")
        fh.write("| " + " | ".join(["---"] * len(headers)) + " |\n")
        for row in rows:
            fh.write("| " + " | ".join(fmt(row.get(header, "")) for header in headers) + " |\n")


def compare_sort_key(row: dict[str, object]) -> tuple[int, float, str]:
    dimension_order = {
        "branches": 0,
        "threadcount": 1,
        "hotbuckets": 2,
        "sharedreads": 3,
        "auxreads": 4,
        "maxretries": 5,
        "full": 6,
    }
    scan_value = str(row.get("scan_value", ""))
    try:
        numeric_value = float(scan_value)
    except ValueError:
        numeric_value = math.inf
    return (dimension_order.get(str(row.get("dimension", "")), 99), numeric_value, scan_value)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result-dir", required=True)
    args = parser.parse_args()

    result_dir = Path(args.result_dir)
    manifest_path = result_dir / "scan_manifest.csv"
    if not manifest_path.exists():
        raise SystemExit(f"manifest not found: {manifest_path}")

    manifest_rows = list(csv.DictReader(manifest_path.open(encoding="utf-8-sig", newline="")))
    run_rows: list[dict[str, object]] = []

    for row in manifest_rows:
        parsed = parse_ycsb_output(Path(row["run_output"]), row["mode"], row["scenario"])
        combined: dict[str, object] = dict(row)
        combined.update(parsed)
        run_rows.append(combined)

    run_fields = list(manifest_rows[0].keys()) + [
        "exists",
        "throughput_ops",
        "task_ops",
        "task_ok",
        "success_pct",
        "success_tps",
        "attempt_ops",
        "attempt_per_task",
        "task_p95_ms",
        "failures",
    ]
    write_csv(result_dir / "scan_runs.csv", run_rows, run_fields)

    group_keys = [
        "profile",
        "dimension",
        "scan_value",
        "scenario",
        "layout",
        "candidate_source",
        "request_distribution",
        "branches",
        "threadcount",
        "hotbuckets",
        "sharedreads",
        "auxreads",
        "maxretries",
        "operationcount",
        "recordcount",
        "mode",
    ]
    grouped: dict[tuple[str, ...], list[dict[str, object]]] = defaultdict(list)
    for row in run_rows:
        grouped[tuple(str(row[key]) for key in group_keys)].append(row)

    summary_rows: list[dict[str, object]] = []
    for key, rows in sorted(grouped.items()):
        base = dict(zip(group_keys, key))
        failures = " | ".join(
            f"rep{row['rep']}:{row['failures']}" for row in rows if str(row.get("failures", ""))
        )
        summary_rows.append(
            {
                **base,
                "reps": len(rows),
                "avg_throughput_ops": avg([float(row["throughput_ops"]) for row in rows]),
                "sd_throughput_ops": sd([float(row["throughput_ops"]) for row in rows]),
                "avg_success_pct": avg([float(row["success_pct"]) for row in rows]),
                "avg_success_tps": avg([float(row["success_tps"]) for row in rows]),
                "sd_success_tps": sd([float(row["success_tps"]) for row in rows]),
                "avg_attempt_per_task": avg([float(row["attempt_per_task"]) for row in rows]),
                "avg_p95_ms": avg([float(row["task_p95_ms"]) for row in rows]),
                "failures": failures,
            }
        )

    summary_fields = group_keys + [
        "reps",
        "avg_throughput_ops",
        "sd_throughput_ops",
        "avg_success_pct",
        "avg_success_tps",
        "sd_success_tps",
        "avg_attempt_per_task",
        "avg_p95_ms",
        "failures",
    ]
    write_csv(result_dir / "scan_summary.csv", summary_rows, summary_fields)

    by_config: dict[tuple[str, ...], dict[str, dict[str, object]]] = defaultdict(dict)
    compare_keys = [key for key in group_keys if key != "mode"]
    for row in summary_rows:
        by_config[tuple(str(row[key]) for key in compare_keys)][str(row["mode"])] = row

    compare_rows: list[dict[str, object]] = []
    for key, modes in sorted(by_config.items()):
        if "baseline" not in modes or "tree" not in modes:
            continue
        baseline = modes["baseline"]
        tree = modes["tree"]
        baseline_tps = float(baseline["avg_success_tps"])
        tree_tps = float(tree["avg_success_tps"])
        speedup = tree_tps / baseline_tps if baseline_tps > 0 else math.nan
        shared_reads = float(baseline["sharedreads"])
        branches = float(baseline["branches"])
        aux_reads = float(baseline["auxreads"])
        shared_ratio = shared_reads / (shared_reads + branches * (1 + aux_reads)) if shared_reads + branches * (1 + aux_reads) else 0.0
        conflict_index = float(baseline["threadcount"]) / float(baseline["hotbuckets"])
        compare_rows.append(
            {
                **dict(zip(compare_keys, key)),
                "baseline_success_tps": baseline_tps,
                "tree_success_tps": tree_tps,
                "tree_over_baseline": speedup,
                "baseline_success_pct": float(baseline["avg_success_pct"]),
                "tree_success_pct": float(tree["avg_success_pct"]),
                "baseline_p95_ms": float(baseline["avg_p95_ms"]),
                "tree_p95_ms": float(tree["avg_p95_ms"]),
                "shared_read_ratio": shared_ratio,
                "conflict_index": conflict_index,
            }
        )

    compare_fields = compare_keys + [
        "baseline_success_tps",
        "tree_success_tps",
        "tree_over_baseline",
        "baseline_success_pct",
        "tree_success_pct",
        "baseline_p95_ms",
        "tree_p95_ms",
        "shared_read_ratio",
        "conflict_index",
    ]
    compare_rows.sort(key=compare_sort_key)
    write_csv(result_dir / "scan_compare.csv", compare_rows, compare_fields)
    write_markdown(result_dir / "scan_compare.md", compare_rows)

    print(f"Wrote {result_dir / 'scan_runs.csv'}")
    print(f"Wrote {result_dir / 'scan_summary.csv'}")
    print(f"Wrote {result_dir / 'scan_compare.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
