#!/usr/bin/env python3
"""Draw SVG trend curves from scan_compare.csv."""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path


WIDTH = 760
HEIGHT = 460
LEFT = 82
RIGHT = 34
TOP = 42
BOTTOM = 78


def fnum(value: str) -> float:
    try:
        return float(value)
    except ValueError:
        return math.nan


def load_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise SystemExit(f"compare csv not found: {path}")
    return list(csv.DictReader(path.open(encoding="utf-8-sig", newline="")))


def pretty(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.2f}"


def axis_ticks(min_value: float, max_value: float, count: int = 5) -> list[float]:
    if math.isclose(min_value, max_value):
        return [min_value]
    step = (max_value - min_value) / (count - 1)
    return [min_value + step * i for i in range(count)]


def draw_chart(
    rows: list[dict[str, str]],
    dimension: str,
    x_key: str,
    x_label: str,
    title: str,
    output_path: Path,
    reverse_x: bool = False,
) -> None:
    points: list[tuple[float, float, str]] = []
    for row in rows:
        if row["dimension"] != dimension:
            continue
        x = fnum(row[x_key])
        y = fnum(row["tree_over_baseline"])
        if math.isnan(x) or math.isnan(y):
            continue
        points.append((x, y, row["scan_value"]))

    points.sort(key=lambda item: item[0], reverse=reverse_x)
    if not points:
        output_path.write_text(f"<svg xmlns='http://www.w3.org/2000/svg'><text x='10' y='24'>No data for {dimension}</text></svg>", encoding="utf-8")
        return

    x_values = [point[0] for point in points]
    y_values = [point[1] for point in points]
    x_min, x_max = min(x_values), max(x_values)
    y_min = 0.0
    y_max = max(y_values) * 1.15
    if y_max < 1.0:
        y_max = 1.0

    plot_w = WIDTH - LEFT - RIGHT
    plot_h = HEIGHT - TOP - BOTTOM

    def sx(value: float) -> float:
        if math.isclose(x_min, x_max):
            return LEFT + plot_w / 2
        scaled = (value - x_min) / (x_max - x_min)
        return LEFT + scaled * plot_w

    def sy(value: float) -> float:
        if math.isclose(y_min, y_max):
            return TOP + plot_h / 2
        return TOP + plot_h - ((value - y_min) / (y_max - y_min)) * plot_h

    polyline = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y, _label in points)
    y_ticks = axis_ticks(y_min, y_max)

    svg: list[str] = []
    svg.append(f"<svg xmlns='http://www.w3.org/2000/svg' width='{WIDTH}' height='{HEIGHT}' viewBox='0 0 {WIDTH} {HEIGHT}'>")
    svg.append("<rect width='100%' height='100%' fill='#fbfaf6'/>")
    svg.append(f"<text x='{LEFT}' y='26' font-family='Georgia, serif' font-size='22' fill='#23312b'>{title}</text>")
    svg.append(f"<text x='{WIDTH - RIGHT}' y='26' text-anchor='end' font-family='Consolas, monospace' font-size='12' fill='#68766d'>TREE / baseline success TPS</text>")

    for tick in y_ticks:
        y = sy(tick)
        svg.append(f"<line x1='{LEFT}' y1='{y:.1f}' x2='{WIDTH - RIGHT}' y2='{y:.1f}' stroke='#e0ddd3' stroke-width='1'/>")
        svg.append(f"<text x='{LEFT - 10}' y='{y + 4:.1f}' text-anchor='end' font-family='Consolas, monospace' font-size='12' fill='#68766d'>{tick:.2f}x</text>")

    svg.append(f"<line x1='{LEFT}' y1='{TOP + plot_h}' x2='{WIDTH - RIGHT}' y2='{TOP + plot_h}' stroke='#23312b' stroke-width='1.2'/>")
    svg.append(f"<line x1='{LEFT}' y1='{TOP}' x2='{LEFT}' y2='{TOP + plot_h}' stroke='#23312b' stroke-width='1.2'/>")
    svg.append(f"<polyline points='{polyline}' fill='none' stroke='#b3542a' stroke-width='3.2' stroke-linejoin='round' stroke-linecap='round'/>")

    for x, y, label in points:
        px = sx(x)
        py = sy(y)
        svg.append(f"<circle cx='{px:.1f}' cy='{py:.1f}' r='5.5' fill='#23312b'/>")
        svg.append(f"<text x='{px:.1f}' y='{py - 11:.1f}' text-anchor='middle' font-family='Consolas, monospace' font-size='12' fill='#23312b'>{y:.2f}x</text>")
        svg.append(f"<text x='{px:.1f}' y='{TOP + plot_h + 24}' text-anchor='middle' font-family='Consolas, monospace' font-size='12' fill='#68766d'>{label}</text>")

    svg.append(f"<text x='{LEFT + plot_w / 2}' y='{HEIGHT - 24}' text-anchor='middle' font-family='Consolas, monospace' font-size='13' fill='#23312b'>{x_label}</text>")
    svg.append("<text x='16' y='230' transform='rotate(-90 16 230)' text-anchor='middle' font-family='Consolas, monospace' font-size='13' fill='#23312b'>speedup</text>")
    svg.append("</svg>")
    output_path.write_text("\n".join(svg), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result-dir", required=True)
    args = parser.parse_args()

    result_dir = Path(args.result_dir)
    rows = load_rows(result_dir / "scan_compare.csv")
    plots_dir = result_dir / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)

    charts = [
        (
            "branches",
            "branches",
            "branches",
            "TREE speedup vs. branch count",
            plots_dir / "tree_speedup_by_branches.svg",
            False,
        ),
        (
            "sharedreads",
            "shared_read_ratio",
            "shared read ratio; tick labels show raw sharedreads",
            "TREE speedup vs. shared-read ratio",
            plots_dir / "tree_speedup_by_shared_reads.svg",
            False,
        ),
        (
            "hotbuckets",
            "conflict_index",
            "conflict index = threadcount / hotbuckets; tick labels show hotbuckets",
            "TREE speedup vs. hotspot conflict strength",
            plots_dir / "tree_speedup_by_conflict.svg",
            False,
        ),
    ]

    for dimension, x_key, x_label, title, output, reverse_x in charts:
        draw_chart(rows, dimension, x_key, x_label, title, output, reverse_x)

    index = plots_dir / "plot_index.md"
    index.write_text(
        "\n".join(
            [
                "# YCSB TREE parameter scan plots",
                "",
                "- [TREE speedup vs. branch count](tree_speedup_by_branches.svg)",
                "- [TREE speedup vs. shared-read ratio](tree_speedup_by_shared_reads.svg)",
                "- [TREE speedup vs. hotspot conflict strength](tree_speedup_by_conflict.svg)",
                "",
                "The y-axis is `tree_success_tps / baseline_success_tps` from `scan_compare.csv`.",
            ]
        ),
        encoding="utf-8",
    )
    print(f"Wrote plots under {plots_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
