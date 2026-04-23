#!/usr/bin/env python3
"""Build one detailed CSV that catalogs all YCSB experiment results in results/."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
OUTPUT = RESULTS / "all_ycsb_experiments_detailed.csv"


FIELDNAMES = [
    "source_suite",
    "source_file",
    "row_type",
    "experiment_family",
    "layer",
    "dataset_variant",
    "scenario",
    "layout",
    "candidate_source",
    "mode",
    "workload",
    "config",
    "profile",
    "dimension",
    "scan_value",
    "rep",
    "reps",
    "request_distribution",
    "branches",
    "threadcount",
    "hotbuckets",
    "sharedreads",
    "auxreads",
    "maxretries",
    "operationcount",
    "recordcount",
    "hotkeys",
    "load_output",
    "run_output",
    "load_exit_code",
    "run_exit_code",
    "throughput_ops",
    "success_pct",
    "success_tps",
    "attempt_per_task",
    "p95_ms",
    "p95_us",
    "task_metric",
    "task_ops",
    "task_ok",
    "attempt_ops",
    "baseline_success_tps",
    "shortcert_success_tps",
    "tree_success_tps",
    "tree_over_baseline",
    "tree_over_shortcert",
    "baseline_success_pct",
    "tree_success_pct",
    "baseline_p95_ms",
    "tree_p95_ms",
    "baseline_attempts",
    "tree_attempts",
    "read_ops",
    "update_ops",
    "read_ok_pct",
    "update_ok_pct",
    "read_p95_ms",
    "update_p95_ms",
    "read_failures",
    "update_failures",
    "failures",
    "extra_metric",
    "notes",
]


SUITE_DEFAULTS: dict[str, dict[str, str]] = {
    "ycsb_compare": {
        "source_suite": "ycsb_compare",
        "experiment_family": "treeagent_standard",
        "dataset_variant": "standard",
        "layout": "single",
        "candidate_source": "cand",
        "request_distribution": "zipfian",
        "branches": "8",
        "threadcount": "4",
        "hotbuckets": "8",
        "sharedreads": "8",
        "auxreads": "2",
        "maxretries": "2",
        "operationcount": "200",
        "recordcount": "264",
    },
    "ycsb_compare_scatter": {
        "source_suite": "ycsb_compare_scatter",
        "experiment_family": "treeagent_standard",
        "dataset_variant": "standard",
        "layout": "scatter",
        "candidate_source": "cand",
        "request_distribution": "zipfian",
        "branches": "8",
        "threadcount": "4",
        "hotbuckets": "8",
        "sharedreads": "8",
        "auxreads": "2",
        "maxretries": "2",
        "operationcount": "200",
        "recordcount": "264",
    },
    "ycsb_strong_compare": {
        "source_suite": "ycsb_strong_compare",
        "experiment_family": "treeagent_strong_hot",
        "dataset_variant": "strong-hot",
        "layout": "single",
        "candidate_source": "hint",
        "request_distribution": "zipfian",
        "branches": "8",
        "threadcount": "16",
        "hotbuckets": "1",
        "sharedreads": "8",
        "auxreads": "2",
        "maxretries": "2",
        "operationcount": "2000",
        "recordcount": "25",
    },
    "ycsb_strong_compare_scatter": {
        "source_suite": "ycsb_strong_compare_scatter",
        "experiment_family": "treeagent_strong_hot",
        "dataset_variant": "strong-hot",
        "layout": "scatter",
        "candidate_source": "hint",
        "request_distribution": "zipfian",
        "branches": "8",
        "threadcount": "16",
        "hotbuckets": "2",
        "sharedreads": "8",
        "auxreads": "2",
        "maxretries": "2",
        "operationcount": "2000",
        "recordcount": "50",
    },
    "ycsb_txninc": {
        "source_suite": "ycsb_txninc",
        "experiment_family": "single_path_overhead",
        "dataset_variant": "txn_increment",
        "scenario": "txnincrement",
        "request_distribution": "zipfian",
        "threadcount": "4",
        "operationcount": "2000",
        "recordcount": "20",
        "hotkeys": "8",
        "maxretries": "2",
    },
    "ycsb_native": {
        "source_suite": "ycsb_native",
        "experiment_family": "native_ycsb_reference",
        "dataset_variant": "native-coreworkload",
        "request_distribution": "zipfian",
        "threadcount": "4",
        "operationcount": "2000",
        "recordcount": "1000",
    },
}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def clean(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def as_float(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fmt_float(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:.10g}"


def rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def blank_row(source_file: Path, row_type: str, defaults: dict[str, str] | None = None) -> dict[str, str]:
    row = {name: "" for name in FIELDNAMES}
    row["source_file"] = rel(source_file)
    row["row_type"] = row_type
    if defaults:
        row.update(defaults)
    return row


def parse_treeagent_config(config: str) -> dict[str, str]:
    result: dict[str, str] = {"config": config}
    parts = config.split("_")

    if parts:
        result["scenario"] = parts[0]

    if "scatter" in parts:
        result["layout"] = "scatter"
    elif "hot" not in parts:
        result.setdefault("layout", "single")

    if "hot" in parts:
        result["dataset_variant"] = "strong-hot"
        result["candidate_source"] = "hint"

    if "baseline" in parts:
        idx = parts.index("baseline")
        if idx + 1 < len(parts) and parts[idx + 1] == "shortcert":
            result["mode"] = "baseline_shortcert"
        else:
            result["mode"] = "baseline"
    elif "tree" in parts:
        result["mode"] = "tree"

    return result


def parse_txninc_config(config: str) -> dict[str, str]:
    result = {"config": config, "scenario": "txnincrement"}
    if config.endswith("_tree"):
        result["mode"] = "tree"
    elif config.endswith("_baseline"):
        result["mode"] = "baseline"
    return result


def parse_rep_from_file(filename: str) -> str:
    match = re.search(r"_rep(\d+)", filename)
    return match.group(1) if match else ""


def normalize_success_tps(throughput: str, success_pct: str) -> str:
    throughput_value = as_float(throughput)
    success_pct_value = as_float(success_pct)
    if throughput_value is None or success_pct_value is None:
        return ""
    return fmt_float(throughput_value * success_pct_value / 100.0)


def add_treeagent_run_rows(rows: list[dict[str, str]], suite: str, filename: str) -> None:
    path = RESULTS / suite / filename
    defaults = SUITE_DEFAULTS[suite]
    for src in read_csv(path):
        row = blank_row(path, "run", defaults)
        row.update(parse_treeagent_config(src.get("config", "")))
        row["workload"] = "TreeAgentWorkload"
        row["rep"] = src.get("rep", "") or parse_rep_from_file(src.get("file", ""))
        row["run_output"] = src.get("file", "")
        row["throughput_ops"] = clean(src.get("throughput_ops"))
        row["success_pct"] = clean(src.get("success_pct") or src.get("task_success_pct"))
        row["success_tps"] = clean(src.get("success_tps")) or normalize_success_tps(
            row["throughput_ops"], row["success_pct"]
        )
        row["attempt_per_task"] = clean(src.get("attempt_per_task"))
        row["p95_ms"] = clean(src.get("p95_ms"))
        row["p95_us"] = clean(src.get("task_p95_us"))
        if row["p95_us"] and not row["p95_ms"]:
            row["p95_ms"] = fmt_float(as_float(row["p95_us"]) / 1000.0 if as_float(row["p95_us"]) is not None else None)
        row["task_metric"] = clean(src.get("task_metric"))
        row["task_ops"] = clean(src.get("task_ops"))
        row["task_ok"] = clean(src.get("task_ok") or src.get("ok"))
        row["attempt_ops"] = clean(src.get("attempt_ops"))
        row["failures"] = clean(src.get("failures") or src.get("top_failures"))
        rows.append(row)


def add_treeagent_summary_rows(rows: list[dict[str, str]], suite: str, filename: str) -> None:
    path = RESULTS / suite / filename
    defaults = SUITE_DEFAULTS[suite]
    for src in read_csv(path):
        row = blank_row(path, "summary", defaults)
        row.update(parse_treeagent_config(src.get("config", "")))
        row["workload"] = "TreeAgentWorkload"
        row["reps"] = clean(src.get("reps") or src.get("runs"))
        row["throughput_ops"] = clean(src.get("avg_throughput_ops"))
        row["success_pct"] = clean(src.get("avg_success_pct"))
        row["success_tps"] = clean(src.get("avg_success_tps")) or normalize_success_tps(
            row["throughput_ops"], row["success_pct"]
        )
        row["attempt_per_task"] = clean(src.get("avg_attempt_per_task"))
        row["p95_ms"] = clean(src.get("avg_p95_ms"))
        row["p95_us"] = clean(src.get("avg_p95_us"))
        if row["p95_us"] and not row["p95_ms"]:
            row["p95_ms"] = fmt_float(as_float(row["p95_us"]) / 1000.0 if as_float(row["p95_us"]) is not None else None)
        row["failures"] = clean(src.get("failures"))
        rows.append(row)


def add_txninc_rows(rows: list[dict[str, str]], filename: str, row_type: str) -> None:
    path = RESULTS / "ycsb_txninc" / filename
    defaults = SUITE_DEFAULTS["ycsb_txninc"]
    for src in read_csv(path):
        row = blank_row(path, row_type, defaults)
        row.update(parse_txninc_config(src.get("config", "")))
        row["workload"] = "TxnIncrementWorkload"
        row["rep"] = clean(src.get("rep"))
        row["reps"] = clean(src.get("reps"))
        row["throughput_ops"] = clean(src.get("throughput_ops") or src.get("avg_throughput_ops"))
        row["success_pct"] = clean(src.get("success_pct") or src.get("avg_success_pct"))
        row["success_tps"] = clean(src.get("success_tps") or src.get("avg_success_tps"))
        row["attempt_per_task"] = clean(src.get("attempt_per_task") or src.get("avg_attempt_per_task"))
        row["p95_ms"] = clean(src.get("p95_ms") or src.get("avg_p95_ms"))
        row["failures"] = clean(src.get("failures"))
        rows.append(row)


def add_native_rows(rows: list[dict[str, str]], filename: str, row_type: str) -> None:
    path = RESULTS / "ycsb_native" / filename
    defaults = SUITE_DEFAULTS["ycsb_native"]
    for src in read_csv(path):
        row = blank_row(path, row_type, defaults)
        row["workload"] = clean(src.get("workload") or src.get("config"))
        row["config"] = row["workload"]
        row["rep"] = clean(src.get("rep"))
        row["reps"] = clean(src.get("reps"))
        row["throughput_ops"] = clean(src.get("throughput_ops") or src.get("avg_throughput_ops"))
        row["read_ops"] = clean(src.get("read_ops"))
        row["update_ops"] = clean(src.get("update_ops"))
        row["read_ok_pct"] = clean(src.get("read_ok_pct") or src.get("avg_read_ok_pct"))
        row["update_ok_pct"] = clean(src.get("update_ok_pct") or src.get("avg_update_ok_pct"))
        row["read_p95_ms"] = clean(src.get("read_p95_ms") or src.get("avg_read_p95_ms"))
        row["update_p95_ms"] = clean(src.get("update_p95_ms") or src.get("avg_update_p95_ms"))
        row["read_failures"] = clean(src.get("read_failures"))
        row["update_failures"] = clean(src.get("update_failures"))
        rows.append(row)


def add_param_rows(rows: list[dict[str, str]], suite: str, filename: str, row_type: str) -> None:
    path = RESULTS / suite / filename
    for src in read_csv(path):
        row = blank_row(path, row_type)
        row["source_suite"] = suite
        row["experiment_family"] = "treeagent_param_scan"
        row["dataset_variant"] = "strong-hot" if src.get("candidate_source") == "hint" else "standard"
        row["workload"] = "TreeAgentWorkload"

        for key in [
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
            "rep",
            "reps",
            "load_output",
            "run_output",
            "load_exit_code",
            "run_exit_code",
        ]:
            row[key] = clean(src.get(key))

        row["config"] = "_".join(
            part
            for part in [
                row["profile"],
                row["dimension"],
                row["scan_value"],
                row["mode"],
                f"rep{row['rep']}" if row["rep"] else "",
            ]
            if part
        )
        row["throughput_ops"] = clean(src.get("throughput_ops") or src.get("avg_throughput_ops"))
        row["success_pct"] = clean(src.get("success_pct") or src.get("avg_success_pct"))
        row["success_tps"] = clean(src.get("success_tps") or src.get("avg_success_tps"))
        row["attempt_per_task"] = clean(src.get("attempt_per_task") or src.get("avg_attempt_per_task"))
        row["p95_ms"] = clean(src.get("task_p95_ms") or src.get("avg_p95_ms"))
        row["task_ops"] = clean(src.get("task_ops"))
        row["task_ok"] = clean(src.get("task_ok"))
        row["attempt_ops"] = clean(src.get("attempt_ops"))
        row["baseline_success_tps"] = clean(src.get("baseline_success_tps"))
        row["shortcert_success_tps"] = clean(src.get("shortcert_success_tps"))
        row["tree_success_tps"] = clean(src.get("tree_success_tps"))
        row["tree_over_baseline"] = clean(src.get("tree_over_baseline"))
        row["tree_over_shortcert"] = clean(src.get("tree_over_shortcert"))
        row["baseline_success_pct"] = clean(src.get("baseline_success_pct"))
        row["tree_success_pct"] = clean(src.get("tree_success_pct"))
        row["baseline_p95_ms"] = clean(src.get("baseline_p95_ms"))
        row["tree_p95_ms"] = clean(src.get("tree_p95_ms"))
        row["failures"] = clean(src.get("failures"))
        rows.append(row)


def add_master_table(rows: list[dict[str, str]]) -> None:
    path = RESULTS / "experiment_master_table.csv"
    for src in read_csv(path):
        row = blank_row(path, "derived_master")
        row["source_suite"] = "experiment_master_table"
        row["experiment_family"] = "derived_overview"
        row["layer"] = clean(src.get("layer"))
        row["workload"] = clean(src.get("workload"))
        row["layout"] = clean(src.get("layout"))
        row["mode"] = clean(src.get("mode"))
        row["config"] = "_".join(part for part in [row["layer"], row["workload"], row["layout"], row["mode"]] if part)
        row["throughput_ops"] = clean(src.get("avg_throughput_ops"))
        row["success_pct"] = clean(src.get("success_pct"))
        row["success_tps"] = clean(src.get("success_tps"))
        row["p95_ms"] = clean(src.get("p95_ms"))
        row["extra_metric"] = clean(src.get("extra_metric"))
        row["notes"] = clean(src.get("notes"))
        rows.append(row)


def add_strong_vs_standard_table(rows: list[dict[str, str]]) -> None:
    path = RESULTS / "ycsb_strong_compare" / "strong_vs_standard_table.csv"
    for src in read_csv(path):
        row = blank_row(path, "derived_compare")
        row["source_suite"] = "strong_vs_standard_table"
        row["experiment_family"] = "derived_strong_vs_standard"
        row["workload"] = "TreeAgentWorkload"
        row["config"] = f"{src.get('scenario', '')} | {src.get('dataset', '')}"
        scenario_layout = clean(src.get("scenario")).split()
        if scenario_layout:
          row["scenario"] = scenario_layout[0]
        if len(scenario_layout) > 1:
          row["layout"] = scenario_layout[1]
        dataset = clean(src.get("dataset"))
        row["dataset_variant"] = "strong-hot" if "strong" in dataset.lower() else "standard"
        row["candidate_source"] = "hint" if row["dataset_variant"] == "strong-hot" else "cand"
        row["baseline_success_tps"] = clean(src.get("baseline_success_tps"))
        row["shortcert_success_tps"] = clean(src.get("shortcert_success_tps"))
        row["tree_success_tps"] = clean(src.get("tree_success_tps"))
        row["tree_over_baseline"] = clean(src.get("tree_vs_baseline"))
        row["tree_over_shortcert"] = clean(src.get("tree_vs_shortcert"))
        row["baseline_success_pct"] = clean(src.get("baseline_success_pct"))
        row["tree_success_pct"] = clean(src.get("tree_success_pct"))
        row["baseline_p95_ms"] = clean(src.get("baseline_p95_ms"))
        row["tree_p95_ms"] = clean(src.get("tree_p95_ms"))
        row["baseline_attempts"] = clean(src.get("baseline_attempts"))
        row["tree_attempts"] = clean(src.get("tree_attempts"))
        rows.append(row)


def build_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []

    add_treeagent_run_rows(rows, "ycsb_compare", "ycsb_compare_runs.csv")
    add_treeagent_summary_rows(rows, "ycsb_compare", "ycsb_compare_summary.csv")
    add_treeagent_run_rows(rows, "ycsb_compare_scatter", "ycsb_compare_scatter_runs.csv")
    add_treeagent_summary_rows(rows, "ycsb_compare_scatter", "ycsb_compare_scatter_summary.csv")

    add_treeagent_run_rows(rows, "ycsb_strong_compare", "ycsb_strong_compare_runs.csv")
    add_treeagent_summary_rows(rows, "ycsb_strong_compare", "ycsb_strong_compare_summary.csv")
    add_treeagent_run_rows(rows, "ycsb_strong_compare_scatter", "ycsb_strong_compare_scatter_runs.csv")
    add_treeagent_summary_rows(rows, "ycsb_strong_compare_scatter", "ycsb_strong_compare_scatter_summary.csv")

    add_txninc_rows(rows, "ycsb_txninc_runs.csv", "run")
    add_txninc_rows(rows, "ycsb_txninc_summary.csv", "summary")

    add_native_rows(rows, "ycsb_native_runs.csv", "run")
    add_native_rows(rows, "ycsb_native_summary.csv", "summary")

    add_param_rows(rows, "ycsb_param_scan", "scan_runs.csv", "run")
    add_param_rows(rows, "ycsb_param_scan", "scan_summary.csv", "summary")
    add_param_rows(rows, "ycsb_param_scan", "scan_compare.csv", "compare")
    add_param_rows(rows, "ycsb_param_curves", "scan_runs.csv", "run")
    add_param_rows(rows, "ycsb_param_curves", "scan_summary.csv", "summary")
    add_param_rows(rows, "ycsb_param_curves", "scan_compare.csv", "compare")

    add_master_table(rows)
    add_strong_vs_standard_table(rows)
    return rows


def main() -> int:
    rows = build_rows()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
