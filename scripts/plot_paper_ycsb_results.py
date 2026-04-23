#!/usr/bin/env python3
"""Generate paper-ready SVG line charts from the unified YCSB experiment CSV.

The script is intentionally dependency-free. It reads
results/all_ycsb_experiments_detailed.csv and writes vector SVG figures that can
be inserted into Word/PPT or converted to PDF by a browser/Inkscape.
"""

from __future__ import annotations

import argparse
import csv
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean, stdev
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "results" / "all_ycsb_experiments_detailed.csv"
DEFAULT_OUTPUT = ROOT / "results" / "paper_figures"


BLUE = "#0072B2"
ORANGE = "#D55E00"
GREEN = "#009E73"
PURPLE = "#6A3D9A"
GRAY = "#6B7280"
DARK = "#111827"
GRID = "#E5E7EB"
LIGHT_BG = "#FFFFFF"


DIMENSION_LABELS = {
    "branches": "Branch count",
    "threadcount": "Client threads",
    "hotbuckets": "Hot buckets",
    "sharedreads": "Shared reads",
    "auxreads": "Aux reads per branch",
    "maxretries": "Max retries",
}


@dataclass(frozen=True)
class Point:
    x: float
    label: str
    y: float
    baseline_tps: float | None = None
    tree_tps: float | None = None
    baseline_success_pct: float | None = None
    tree_success_pct: float | None = None
    baseline_p95_ms: float | None = None
    tree_p95_ms: float | None = None


def fnum(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
        if math.isnan(parsed):
            return None
        return parsed
    except ValueError:
        return None


def fmt(value: float, digits: int = 2) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.{digits}f}"


def escape(text: object) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def load_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def ensure_all_csv(input_path: Path) -> None:
    if input_path.exists():
        return
    raise SystemExit(
        f"Missing {input_path}. Run: python scripts/build_all_ycsb_experiments_csv.py"
    )


def compare_points(rows: list[dict[str, str]], source_suite: str, dimension: str) -> list[Point]:
    points: list[Point] = []
    for row in rows:
        if row["row_type"] != "compare":
            continue
        if row["source_suite"] != source_suite or row["dimension"] != dimension:
            continue
        speedup = fnum(row["tree_over_baseline"])
        scan_value = fnum(row["scan_value"])
        if speedup is None or scan_value is None:
            continue
        points.append(
            Point(
                x=scan_value,
                label=row["scan_value"],
                y=speedup,
                baseline_tps=fnum(row["baseline_success_tps"]),
                tree_tps=fnum(row["tree_success_tps"]),
                baseline_success_pct=fnum(row["baseline_success_pct"]),
                tree_success_pct=fnum(row["tree_success_pct"]),
                baseline_p95_ms=fnum(row["baseline_p95_ms"]),
                tree_p95_ms=fnum(row["tree_p95_ms"]),
            )
        )
    return sorted(points, key=lambda point: point.x)


def choose_dimension_points(rows: list[dict[str, str]], dimension: str) -> list[Point]:
    # Reps=3 curve scan is preferred for the three paper headline curves.
    if dimension in {"branches", "hotbuckets", "sharedreads"}:
        points = compare_points(rows, "ycsb_param_curves", dimension)
        if points:
            return points
    return compare_points(rows, "ycsb_param_scan", dimension)


def derived_strong_points(rows: list[dict[str, str]]) -> dict[str, list[Point]]:
    grouped: dict[str, list[Point]] = defaultdict(list)
    order = {"standard": 0.0, "strong-hot": 1.0}
    for row in rows:
        if row["source_suite"] != "strong_vs_standard_table":
            continue
        speedup = fnum(row["tree_over_baseline"])
        if speedup is None:
            continue
        variant = row["dataset_variant"]
        label = "Standard" if variant == "standard" else "Strong-hot"
        key = f"{row['scenario']} {row['layout']}".strip()
        grouped[key].append(Point(x=order.get(variant, 0.0), label=label, y=speedup))
    for key in list(grouped.keys()):
        grouped[key] = sorted(grouped[key], key=lambda point: point.x)
    return dict(sorted(grouped.items()))


def run_stat_points(
    rows: list[dict[str, str]],
    source_suite: str,
    dimension: str,
    mode: str,
    metric: str,
) -> list[tuple[float, str, float, float]]:
    grouped: dict[tuple[float, str], list[float]] = defaultdict(list)
    for row in rows:
        if row["row_type"] != "run":
            continue
        if row["source_suite"] != source_suite or row["dimension"] != dimension or row["mode"] != mode:
            continue
        x = fnum(row["scan_value"])
        y = fnum(row[metric])
        if x is None or y is None:
            continue
        grouped[(x, row["scan_value"])].append(y)
    result = []
    for (x, label), values in grouped.items():
        result.append((x, label, mean(values), stdev(values) if len(values) > 1 else 0.0))
    return sorted(result)


def nice_ticks(max_value: float, count: int = 5) -> list[float]:
    if max_value <= 0:
        return [0, 1]
    raw_step = max_value / max(1, count - 1)
    power = 10 ** math.floor(math.log10(raw_step))
    for factor in (1, 2, 2.5, 5, 10):
        step = factor * power
        if step >= raw_step:
            break
    top = math.ceil(max_value / step) * step
    ticks = []
    value = 0.0
    while value <= top + step / 2:
        ticks.append(value)
        value += step
    return ticks


class Svg:
    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height
        self.parts: list[str] = [
            f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}'>",
            f"<rect width='{width}' height='{height}' fill='{LIGHT_BG}'/>",
            "<style>",
            "text { font-family: 'Times New Roman', 'Nimbus Roman', Georgia, serif; fill: #111827; }",
            ".axis { stroke: #111827; stroke-width: 1.1; }",
            ".grid { stroke: #E5E7EB; stroke-width: 0.8; }",
            ".caption { font-size: 15px; font-weight: 700; }",
            ".label { font-size: 12px; }",
            ".tick { font-size: 10.5px; fill: #374151; }",
            ".legend { font-size: 11px; }",
            "</style>",
        ]

    def add(self, item: str) -> None:
        self.parts.append(item)

    def save(self, path: Path) -> None:
        self.parts.append("</svg>")
        path.write_text("\n".join(self.parts), encoding="utf-8")


def draw_axes(
    svg: Svg,
    x: float,
    y: float,
    w: float,
    h: float,
    x_labels: list[str],
    y_ticks: list[float],
    y_max: float,
    y_label: str,
    x_label: str,
    title: str,
) -> tuple[callable, callable]:
    plot_left = x + 54
    plot_top = y + 30
    plot_w = w - 72
    plot_h = h - 82
    plot_bottom = plot_top + plot_h

    def sx(index: int) -> float:
        if len(x_labels) <= 1:
            return plot_left + plot_w / 2
        return plot_left + plot_w * index / (len(x_labels) - 1)

    def sy(value: float) -> float:
        if y_max <= 0:
            return plot_bottom
        return plot_bottom - plot_h * value / y_max

    svg.add(f"<text x='{x + 4:.1f}' y='{y + 16:.1f}' class='caption'>{escape(title)}</text>")

    for tick in y_ticks:
        yy = sy(tick)
        svg.add(f"<line x1='{plot_left:.1f}' y1='{yy:.1f}' x2='{plot_left + plot_w:.1f}' y2='{yy:.1f}' class='grid'/>")
        tick_text = f"{tick:.1f}" if tick < 10 and abs(tick - round(tick)) > 1e-9 else fmt(tick, 1)
        svg.add(f"<text x='{plot_left - 8:.1f}' y='{yy + 3.5:.1f}' text-anchor='end' class='tick'>{escape(tick_text)}</text>")

    svg.add(f"<line x1='{plot_left:.1f}' y1='{plot_top:.1f}' x2='{plot_left:.1f}' y2='{plot_bottom:.1f}' class='axis'/>")
    svg.add(f"<line x1='{plot_left:.1f}' y1='{plot_bottom:.1f}' x2='{plot_left + plot_w:.1f}' y2='{plot_bottom:.1f}' class='axis'/>")

    for i, label in enumerate(x_labels):
        xx = sx(i)
        svg.add(f"<line x1='{xx:.1f}' y1='{plot_bottom:.1f}' x2='{xx:.1f}' y2='{plot_bottom + 4:.1f}' stroke='#111827'/>")
        svg.add(f"<text x='{xx:.1f}' y='{plot_bottom + 18:.1f}' text-anchor='middle' class='tick'>{escape(label)}</text>")

    svg.add(f"<text x='{plot_left + plot_w / 2:.1f}' y='{y + h - 14:.1f}' text-anchor='middle' class='label'>{escape(x_label)}</text>")
    svg.add(
        f"<text x='{x + 12:.1f}' y='{plot_top + plot_h / 2:.1f}' transform='rotate(-90 {x + 12:.1f} {plot_top + plot_h / 2:.1f})' text-anchor='middle' class='label'>{escape(y_label)}</text>"
    )
    return sx, sy


def draw_polyline(
    svg: Svg,
    xs: list[float],
    ys: list[float],
    color: str,
    width: float = 2.4,
    dash: str | None = None,
) -> None:
    points = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    dash_attr = f" stroke-dasharray='{dash}'" if dash else ""
    svg.add(
        f"<polyline points='{points}' fill='none' stroke='{color}' stroke-width='{width}' stroke-linejoin='round' stroke-linecap='round'{dash_attr}/>"
    )
    for x, y in zip(xs, ys):
        svg.add(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='3.8' fill='{color}' stroke='white' stroke-width='1.1'/>")


def draw_speedup_grid(rows: list[dict[str, str]], output_dir: Path) -> None:
    dimensions = ["branches", "threadcount", "hotbuckets", "sharedreads", "auxreads", "maxretries"]
    all_points = {dimension: choose_dimension_points(rows, dimension) for dimension in dimensions}
    max_y = max(point.y for points in all_points.values() for point in points)
    y_ticks = nice_ticks(max_y * 1.08)
    y_max = y_ticks[-1]

    svg = Svg(1220, 760)
    svg.add("<text x='610' y='30' text-anchor='middle' style='font-size:22px;font-weight:700'>TREE speedup under parameter sweeps</text>")
    svg.add("<text x='610' y='52' text-anchor='middle' style='font-size:12px;fill:#4B5563'>Metric: TREE success TPS / baseline success TPS</text>")

    panel_w = 390
    panel_h = 220
    starts = [(20, 80), (415, 80), (810, 80), (20, 400), (415, 400), (810, 400)]
    letters = ["(a)", "(b)", "(c)", "(d)", "(e)", "(f)"]

    for (x, y), dimension, letter in zip(starts, dimensions, letters):
        points = all_points[dimension]
        labels = [point.label for point in points]
        sx, sy = draw_axes(
            svg,
            x,
            y,
            panel_w,
            panel_h,
            labels,
            y_ticks,
            y_max,
            "Speedup",
            DIMENSION_LABELS[dimension],
            f"{letter} {DIMENSION_LABELS[dimension]}",
        )
        draw_polyline(
            svg,
            [sx(i) for i in range(len(points))],
            [sy(point.y) for point in points],
            ORANGE,
            2.8,
        )
        for i, point in enumerate(points):
            svg.add(f"<text x='{sx(i):.1f}' y='{sy(point.y) - 8:.1f}' text-anchor='middle' class='tick'>{point.y:.2f}x</text>")

    svg.save(output_dir / "fig1_parameter_speedup_grid.svg")


def draw_main_curves(rows: list[dict[str, str]], output_dir: Path) -> None:
    dimensions = ["branches", "sharedreads", "hotbuckets"]
    titles = ["Branch count", "Shared reads", "Hotspot intensity"]
    x_labels = ["Branches", "Shared reads", "Hot buckets"]
    all_points = {dimension: choose_dimension_points(rows, dimension) for dimension in dimensions}
    max_y = max(point.y for points in all_points.values() for point in points)
    y_ticks = nice_ticks(max_y * 1.08)
    y_max = y_ticks[-1]

    svg = Svg(1220, 380)
    svg.add("<text x='610' y='30' text-anchor='middle' style='font-size:22px;font-weight:700'>Headline TREE speedup trends</text>")
    svg.add("<text x='610' y='52' text-anchor='middle' style='font-size:12px;fill:#4B5563'>Reps=3, probe + scatter + strong-hot hint workload</text>")
    for idx, dimension in enumerate(dimensions):
        x = 20 + idx * 398
        points = all_points[dimension]
        labels = [point.label for point in points]
        sx, sy = draw_axes(
            svg,
            x,
            88,
            385,
            260,
            labels,
            y_ticks,
            y_max,
            "Speedup",
            x_labels[idx],
            titles[idx],
        )
        draw_polyline(svg, [sx(i) for i in range(len(points))], [sy(point.y) for point in points], ORANGE, 2.8)
    svg.save(output_dir / "fig2_headline_speedup_curves.svg")


def draw_branch_tps(rows: list[dict[str, str]], output_dir: Path) -> None:
    points = choose_dimension_points(rows, "branches")
    labels = [point.label for point in points]
    max_y = max(max(point.baseline_tps or 0, point.tree_tps or 0) for point in points)
    y_ticks = nice_ticks(max_y * 1.08)
    y_max = y_ticks[-1]

    svg = Svg(720, 470)
    sx, sy = draw_axes(
        svg,
        28,
        38,
        660,
        390,
        labels,
        y_ticks,
        y_max,
        "Success TPS",
        "Branches",
        "Success throughput vs. branch count",
    )
    xs = [sx(i) for i in range(len(points))]
    draw_polyline(svg, xs, [sy(point.baseline_tps or 0) for point in points], BLUE, 2.6)
    draw_polyline(svg, xs, [sy(point.tree_tps or 0) for point in points], ORANGE, 2.6)
    svg.add(f"<line x1='500' y1='55' x2='530' y2='55' stroke='{BLUE}' stroke-width='2.6'/><text x='538' y='59' class='legend'>Baseline</text>")
    svg.add(f"<line x1='500' y1='75' x2='530' y2='75' stroke='{ORANGE}' stroke-width='2.6'/><text x='538' y='79' class='legend'>TREE</text>")
    svg.save(output_dir / "fig3_success_tps_vs_branches.svg")


def draw_standard_vs_strong(rows: list[dict[str, str]], output_dir: Path) -> None:
    grouped = derived_strong_points(rows)
    max_y = max(point.y for points in grouped.values() for point in points)
    y_ticks = nice_ticks(max_y * 1.08)
    y_max = y_ticks[-1]
    labels = ["Standard", "Strong-hot"]
    colors = [BLUE, ORANGE, GREEN, PURPLE]

    svg = Svg(760, 470)
    sx, sy = draw_axes(
        svg,
        32,
        38,
        690,
        390,
        labels,
        y_ticks,
        y_max,
        "Speedup",
        "Dataset variant",
        "Standard vs. strong-hot workloads",
    )

    for idx, (name, points) in enumerate(grouped.items()):
        color = colors[idx % len(colors)]
        draw_polyline(svg, [sx(int(point.x)) for point in points], [sy(point.y) for point in points], color, 2.4)
        last = points[-1]
        svg.add(f"<text x='{sx(int(last.x)) + 8:.1f}' y='{sy(last.y) + 4:.1f}' class='legend' fill='{color}'>{escape(name)}</text>")
    svg.save(output_dir / "fig4_standard_vs_strong_speedup.svg")


def draw_retry_latency(rows: list[dict[str, str]], output_dir: Path) -> None:
    points = choose_dimension_points(rows, "maxretries")
    labels = [point.label for point in points]
    max_y = max(max(point.baseline_p95_ms or 0, point.tree_p95_ms or 0) for point in points)
    y_ticks = nice_ticks(max_y * 1.08)
    y_max = y_ticks[-1]

    svg = Svg(720, 470)
    sx, sy = draw_axes(
        svg,
        28,
        38,
        660,
        390,
        labels,
        y_ticks,
        y_max,
        "P95 latency (ms)",
        "Max retries",
        "P95 latency under retry policy",
    )
    xs = [sx(i) for i in range(len(points))]
    draw_polyline(svg, xs, [sy(point.baseline_p95_ms or 0) for point in points], BLUE, 2.6)
    draw_polyline(svg, xs, [sy(point.tree_p95_ms or 0) for point in points], ORANGE, 2.6)
    svg.add(f"<line x1='500' y1='55' x2='530' y2='55' stroke='{BLUE}' stroke-width='2.6'/><text x='538' y='59' class='legend'>Baseline</text>")
    svg.add(f"<line x1='500' y1='75' x2='530' y2='75' stroke='{ORANGE}' stroke-width='2.6'/><text x='538' y='79' class='legend'>TREE</text>")
    svg.save(output_dir / "fig5_retry_p95_latency.svg")


def write_figure_data(rows: list[dict[str, str]], output_dir: Path) -> None:
    output = output_dir / "paper_figure_data.csv"
    fieldnames = [
        "figure",
        "source_suite",
        "dimension",
        "parameter_value",
        "axis_tick_label",
        "baseline_success_tps",
        "tree_success_tps",
        "tree_over_baseline",
        "baseline_success_pct",
        "tree_success_pct",
        "baseline_p95_ms",
        "tree_p95_ms",
    ]
    out_rows: list[dict[str, str]] = []
    for dimension in ["branches", "threadcount", "hotbuckets", "sharedreads", "auxreads", "maxretries"]:
        source_suite = "ycsb_param_curves" if dimension in {"branches", "hotbuckets", "sharedreads"} else "ycsb_param_scan"
        for point in choose_dimension_points(rows, dimension):
            out_rows.append(
                {
                    "figure": "parameter_sweep",
                    "source_suite": source_suite,
                    "dimension": dimension,
                    "parameter_value": fmt(point.x),
                    "axis_tick_label": point.label,
                    "baseline_success_tps": fmt(point.baseline_tps or 0),
                    "tree_success_tps": fmt(point.tree_tps or 0),
                    "tree_over_baseline": f"{point.y:.4f}",
                    "baseline_success_pct": fmt(point.baseline_success_pct or 0),
                    "tree_success_pct": fmt(point.tree_success_pct or 0),
                    "baseline_p95_ms": fmt(point.baseline_p95_ms or 0) if hasattr(point, "baseline_p95_ms") else "",
                    "tree_p95_ms": fmt(point.tree_p95_ms or 0) if hasattr(point, "tree_p95_ms") else "",
                }
            )
    with output.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(out_rows)


def write_index(output_dir: Path) -> None:
    index = output_dir / "README.md"
    index.write_text(
        "\n".join(
            [
                "# Paper Figures",
                "",
                "Generated by `python scripts/plot_paper_ycsb_results.py`.",
                "",
                "| Figure | File | Suggested use |",
                "| --- | --- | --- |",
                "| Fig. 1 | `fig1_parameter_speedup_grid.svg` | Six-dimensional parameter sweep overview |",
                "| Fig. 2 | `fig2_headline_speedup_curves.svg` | Main paper trend figure |",
                "| Fig. 3 | `fig3_success_tps_vs_branches.svg` | Baseline vs TREE throughput under branch scaling |",
                "| Fig. 4 | `fig4_standard_vs_strong_speedup.svg` | Standard vs strong-hot workload comparison |",
                "| Fig. 5 | `fig5_retry_p95_latency.svg` | Retry policy latency comparison |",
                "",
                "All figures are vector SVGs and use success throughput as the main metric.",
            ]
        ),
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(DEFAULT_INPUT), help="Unified CSV generated by build_all_ycsb_experiments_csv.py")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT), help="Directory for generated paper figures")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_dir = Path(args.output_dir)
    ensure_all_csv(input_path)
    output_dir.mkdir(parents=True, exist_ok=True)

    rows = load_rows(input_path)
    draw_speedup_grid(rows, output_dir)
    draw_main_curves(rows, output_dir)
    draw_branch_tps(rows, output_dir)
    draw_standard_vs_strong(rows, output_dir)
    draw_retry_latency(rows, output_dir)
    write_figure_data(rows, output_dir)
    write_index(output_dir)
    print(f"Wrote paper figures under {output_dir.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
