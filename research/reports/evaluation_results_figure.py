#!/usr/bin/env python3
"""Build the PatternMate user-questionnaire and expert-rating figure."""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import statistics
from pathlib import Path
from statistics import NormalDist
from typing import Iterable, Mapping, Sequence


EXPERIENCE_LABELS = [
    "Express hard-to-describe needs",
    "Fidelity to initial idea",
    "Control over key decisions",
    "Enough design freedom",
    "Understand edit effects",
    "Adjust unexpected results",
    "Sense of ownership",
    "Confidence in physical realization",
    "Willingness to reuse",
    "Willingness to recommend",
]

EXPERT_DIMENSIONS = [
    {
        "id": "d1",
        "name": "Style-rendering consistency",
        "items": ["1.1", "1.2", "1.3", "1.4"],
        "weight": 0.20,
    },
    {
        "id": "d2",
        "name": "Panel-structure completeness",
        "items": ["2.1", "2.2", "2.3", "2.4"],
        "weight": 0.20,
    },
    {
        "id": "d3",
        "name": "Key dimensions and geometry",
        "items": ["3.1", "3.2", "3.3", "3.4"],
        "weight": 0.20,
    },
    {
        "id": "d4",
        "name": "Process details and production marks",
        "items": ["4.1", "4.2", "4.3", "4.4"],
        "weight": 0.15,
    },
    {
        "id": "d5",
        "name": "DXF usability and industrial review",
        "items": ["5.1", "5.2", "5.3", "5.4"],
        "weight": 0.15,
    },
    {
        "id": "d6",
        "name": "Wear effect and body fit",
        "items": ["6.1", "6.2", "6.3"],
        "weight": 0.10,
    },
]


def calculate_sus(answers: Mapping[str, object]) -> float:
    """Return a 0-100 SUS score from the ten standard 1-5 responses."""
    values = []
    for index in range(1, 11):
        key = f"sus_{index}"
        try:
            value = float(answers[key])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("SUS requires 10 SUS items") from error
        if not 1 <= value <= 5:
            raise ValueError("SUS items must be between 1 and 5")
        values.append(value - 1 if index % 2 else 5 - value)
    return sum(values) * 2.5


def _t_critical_975(degrees_of_freedom: int) -> float:
    """Approximate the two-sided 95% Student-t critical value."""
    if degrees_of_freedom <= 0:
        raise ValueError("degrees_of_freedom must be positive")
    z = NormalDist().inv_cdf(0.975)
    v = float(degrees_of_freedom)
    return (
        z
        + (z**3 + z) / (4 * v)
        + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * v**2)
        + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * v**3)
    )


def mean_ci95(values: Iterable[float]) -> tuple[float, float, float]:
    """Return the arithmetic mean and an approximate two-sided 95% CI."""
    data = [float(value) for value in values]
    if not data:
        raise ValueError("at least one value is required")
    mean = statistics.mean(data)
    if len(data) == 1 or all(value == data[0] for value in data):
        return mean, mean, mean
    margin = _t_critical_975(len(data) - 1) * statistics.stdev(data) / math.sqrt(len(data))
    return mean, mean - margin, mean + margin


def summarize_user_database(database_path: Path | str) -> dict:
    """Recompute SUS and study-specific item summaries from submitted responses."""
    connection = sqlite3.connect(str(database_path))
    try:
        rows = connection.execute(
            "SELECT answers_json, updated_at FROM responses "
            "WHERE stage = 'post_system' AND status = 'submitted' ORDER BY rowid"
        ).fetchall()
    finally:
        connection.close()
    if not rows:
        raise ValueError("no submitted post-system responses found")

    answers = [json.loads(row[0]) for row in rows]
    sus_values = [calculate_sus(response) for response in answers]
    sus_mean, sus_low, sus_high = mean_ci95(sus_values)
    experience = []
    for index, label in enumerate(EXPERIENCE_LABELS, 1):
        values = [float(response[f"experience_{index}"]) for response in answers]
        mean, low, high = mean_ci95(values)
        experience.append(
            {"id": f"experience_{index}", "label": label, "values": values, "mean": mean, "ci95": [low, high]}
        )

    updated = [row[1] for row in rows if row[1]]
    return {
        "n": len(answers),
        "as_of": max(updated) if updated else None,
        "sus": {
            "values": sus_values,
            "mean": sus_mean,
            "sd": statistics.stdev(sus_values) if len(sus_values) > 1 else 0.0,
            "median": statistics.median(sus_values),
            "range": [min(sus_values), max(sus_values)],
            "ci95": [sus_low, sus_high],
        },
        "experience": experience,
    }


def summarize_demographics(database_path: Path | str) -> dict:
    """Summarize age and gender for participants paired across pre/post stages."""
    connection = sqlite3.connect(str(database_path))
    try:
        rows = connection.execute(
            "SELECT user_id, stage, answers_json FROM responses "
            "WHERE stage IN ('pre', 'post_system') AND status = 'submitted' ORDER BY user_id"
        ).fetchall()
    finally:
        connection.close()
    by_user = {}
    for user_id, stage, answers_json in rows:
        by_user.setdefault(user_id, {})[stage] = json.loads(answers_json)

    paired = []
    for stages in by_user.values():
        pre = stages.get("pre") or {}
        post = stages.get("post_system") or {}
        if post and pre.get("age_group") and pre.get("gender"):
            paired.append(
                {
                    "sus": calculate_sus(post),
                    "age_group": str(pre["age_group"]),
                    "gender": str(pre["gender"]),
                }
            )
    age_groups = {}
    genders = {}
    for record in paired:
        age = record["age_group"]
        gender = record["gender"]
        age_groups[age] = age_groups.get(age, 0) + 1
        genders[gender] = genders.get(gender, 0) + 1
    return {
        "n_paired": len(paired),
        "age_groups": age_groups,
        "genders": genders,
        "records": paired,
    }


def summarize_expert_reviews(
    review_paths: Sequence[Path | str],
    expected_cases: Sequence[str] | None = None,
    dimensions: Sequence[Mapping[str, object]] | None = None,
) -> dict:
    """Summarize case-level dimension means from fully completed expert files."""
    dimension_defs = list(dimensions or EXPERT_DIMENSIONS)
    records = []
    for path in review_paths:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        records.append(payload)
    if not records:
        raise ValueError("no expert review files found")

    if expected_cases is None:
        expected_cases = [f"P{index:02d}" for index in range(1, 28)]
    expected_cases = list(expected_cases)
    required_items = [str(item) for dimension in dimension_defs for item in dimension["items"]]
    expected_total = len(expected_cases) * len(required_items)

    included = []
    excluded = {}
    for payload in records:
        expert = str(payload.get("expert") or "unknown")
        state = payload.get("state") or {}
        completed = sum(
            1
            for case_id in expected_cases
            for item in required_items
            if str((state.get(case_id) or {}).get("scores", {}).get(item, "")).strip()
        )
        if completed == expected_total:
            included.append(payload)
        else:
            excluded[expert] = f"{completed}/{expected_total} items completed"
    if not included:
        raise ValueError("no expert completed the required cases and items")

    summaries = []
    for dimension in dimension_defs:
        items = [str(item) for item in dimension["items"]]
        case_values = []
        for case_id in expected_cases:
            rater_values = []
            for payload in included:
                scores = payload["state"][case_id]["scores"]
                rater_values.append(statistics.mean(float(scores[item]) for item in items))
            case_values.append(statistics.mean(rater_values))
        mean, low, high = mean_ci95(case_values)
        summaries.append(
            {
                "id": dimension["id"],
                "name": dimension["name"],
                "weight": dimension.get("weight"),
                "case_values": case_values,
                "mean": mean,
                "sd": statistics.stdev(case_values) if len(case_values) > 1 else 0.0,
                "median": statistics.median(case_values),
                "ci95": [low, high],
            }
        )

    return {
        "n_cases": len(expected_cases),
        "n_experts": len(included),
        "included_experts": [str(payload.get("expert") or "unknown") for payload in included],
        "excluded_experts": excluded,
        "dimensions": summaries,
        "as_of": max(str(payload.get("updated_at") or "") for payload in records),
    }


def build_figure(user_summary: Mapping[str, object], expert_summary: Mapping[str, object]):
    """Build a compact bar-based publication figure."""
    import matplotlib.pyplot as plt

    background = "#F7F7F7"
    ink = "#111111"
    muted = "#4E4E4E"
    grid = "#DEDEDE"
    blue = "#087FB8"
    orange = "#D96700"
    charcoal = "#626262"

    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.titleweight": "bold",
            "axes.titlesize": 14,
            "axes.labelsize": 11,
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
        }
    )
    figure = plt.figure(figsize=(14.2, 8.2), dpi=180, facecolor=background)
    layout = figure.add_gridspec(
        2,
        2,
        left=0.065,
        right=0.975,
        bottom=0.09,
        top=0.93,
        width_ratios=[0.72, 1.60],
        height_ratios=[1.15, 0.82],
        wspace=0.44,
        hspace=0.48,
    )
    ax_sus = figure.add_subplot(layout[0, 0])
    ax_exp = figure.add_subplot(layout[0, 1])
    ax_expert = figure.add_subplot(layout[1, :])
    axes = (ax_sus, ax_exp, ax_expert)
    for axis in axes:
        axis.set_facecolor(background)

    # A. SUS as a compact score bar with the conventional reference line.
    sus = user_summary["sus"]
    sus_mean = float(sus["mean"])
    ax_sus.barh([0], [sus_mean], height=0.32, color=blue, edgecolor="none", zorder=2)
    ax_sus.axvline(68, color=orange, linewidth=2.0, linestyle=(0, (4, 3)), zorder=3)
    ax_sus.text(
        sus_mean + 2.0,
        0,
        f"{sus_mean:.1f}",
        color=ink,
        fontsize=14,
        fontweight="bold",
        ha="left",
        va="center",
    )
    ax_sus.text(66.2, 0.27, "68", color=orange, fontsize=10, fontweight="bold", ha="right", va="bottom")
    ax_sus.set_xlim(0, 105)
    ax_sus.set_ylim(-0.62, 0.62)
    ax_sus.set_yticks([])
    ax_sus.set_xticks([0, 20, 40, 60, 80, 100])
    ax_sus.set_xlabel("SUS score")
    ax_sus.set_title(f"(a) System Usability Scale (n = {user_summary['n']})", loc="left", color=ink, pad=12)

    # B. Study-specific items as horizontal bars.
    experience = sorted(user_summary["experience"], key=lambda item: float(item["mean"]))
    labels = [str(item["label"]) for item in experience]
    means = [float(item["mean"]) for item in experience]
    y_values = list(range(len(experience)))
    ax_exp.barh(y_values, means, height=0.58, color=blue, edgecolor="none", zorder=2)
    for y, mean in zip(y_values, means):
        ax_exp.text(mean + 0.10, y, f"{mean:.2f}", ha="left", va="center", color=ink, fontsize=9.5)
    ax_exp.set_yticks(y_values)
    ax_exp.set_yticklabels(labels, color=ink)
    ax_exp.set_xlim(0, 7.35)
    ax_exp.set_xticks(range(1, 8))
    ax_exp.set_xlabel("Rating (1–7)")
    ax_exp.set_title(f"(b) User Experience Ratings (n = {user_summary['n']})", loc="left", color=ink, pad=12)

    # C. Expert dimensions in their questionnaire order.
    dimensions = list(expert_summary["dimensions"])
    y_values = list(range(len(dimensions)))
    expert_means = [float(dimension["mean"]) for dimension in dimensions]
    ax_expert.barh(y_values, expert_means, height=0.58, color=charcoal, edgecolor="none", zorder=2)
    for y, mean in zip(y_values, expert_means):
        ax_expert.text(mean + 0.10, y, f"{mean:.2f}", ha="left", va="center", color=ink, fontsize=10)
    ax_expert.set_yticks(y_values)
    ax_expert.set_yticklabels([str(item["name"]) for item in dimensions], color=ink)
    ax_expert.invert_yaxis()
    ax_expert.set_xlim(0, 7.35)
    ax_expert.set_xticks(range(1, 8))
    ax_expert.set_xlabel("Rating (1–7)")
    ax_expert.set_title(
        f"(c) Expert Pattern Ratings ({expert_summary['n_cases']} cases, {expert_summary['n_experts']} experts)",
        loc="left",
        color=ink,
        pad=12,
    )

    for axis in axes:
        axis.grid(axis="x", color=grid, linewidth=0.8, zorder=0)
        axis.set_axisbelow(True)
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.spines["left"].set_visible(False)
        axis.spines["bottom"].set_color("#A5A5A5")
        axis.tick_params(axis="both", length=0, colors=muted, pad=6)

    return figure


def _style_single_axis(axis):
    """Apply the shared restrained paper style to a standalone chart."""
    axis.set_facecolor("white")
    axis.grid(axis="x", color="#E1E4E8", linewidth=0.8, zorder=0)
    axis.set_axisbelow(True)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    axis.spines["left"].set_visible(False)
    axis.spines["bottom"].set_color("#A5A5A5")
    axis.tick_params(axis="both", length=0, colors="#4E4E4E", labelsize=10, pad=6)
    axis.xaxis.label.set_fontweight("bold")
    axis.yaxis.label.set_fontweight("bold")
    for label in axis.get_xticklabels() + axis.get_yticklabels():
        label.set_fontweight("bold")


def build_sus_distribution_figure(user_summary: Mapping[str, object]):
    """Build a standalone SUS histogram with mean and reference lines."""
    import matplotlib.pyplot as plt

    values = [float(value) for value in user_summary["sus"]["values"]]
    mean = float(user_summary["sus"]["mean"])
    figure, axis = plt.subplots(figsize=(5.3, 4.2), dpi=180, facecolor="white")
    axis.hist(values, bins=list(range(0, 111, 10)), color="#087FB8", edgecolor="white", linewidth=1.2, zorder=2)
    axis.axvline(68, color="#D96700", linewidth=2.0, linestyle=(0, (4, 3)), zorder=3)
    axis.axvline(mean, color="#222222", linewidth=2.2, zorder=3)
    upper = axis.get_ylim()[1]
    axis.text(66.5, upper * 0.96, "68", color="#D96700", fontsize=11, fontweight="bold", ha="right", va="top")
    axis.text(
        0.99,
        1.08,
        f"Mean {mean:.1f}",
        transform=axis.transAxes,
        color="#222222",
        fontsize=12,
        fontweight="bold",
        ha="right",
        va="bottom",
    )
    axis.set_xlim(0, 105)
    axis.set_xticks([0, 20, 40, 60, 80, 100])
    axis.set_xlabel("SUS score", fontsize=11)
    axis.set_ylabel("Participants", fontsize=11)
    axis.set_title("System Usability Scale", loc="left", fontsize=15, fontweight="bold", pad=14)
    _style_single_axis(axis)
    axis.spines["left"].set_visible(True)
    axis.spines["left"].set_color("#A5A5A5")
    axis.tick_params(axis="y", length=3)
    figure.subplots_adjust(left=0.15, right=0.96, bottom=0.16, top=0.82)
    return figure


def build_sus_demographics_figure(
    user_summary: Mapping[str, object], demographic_summary: Mapping[str, object]
):
    """Build one stacked SUS histogram split by gender and shaded by age."""
    import matplotlib.pyplot as plt
    from collections import Counter
    from matplotlib.patches import Patch

    figure, axis = plt.subplots(figsize=(5.3, 4.2), dpi=180, facecolor="white")
    records = list(demographic_summary.get("records", []))
    paired_scores = Counter(round(float(record["sus"]), 6) for record in records)
    all_scores = Counter(round(float(value), 6) for value in user_summary["sus"]["values"])
    unmatched = list((all_scores - paired_scores).elements())
    for value in unmatched:
        records.append({"sus": value, "age_group": "unmatched", "gender": "unmatched"})

    bins = list(range(0, 111, 10))
    age_order = ["18-24", "25-34", "35-44", "45-54", "55+", "prefer_not", "unmatched"]
    age_labels = {"18-24": "18–24", "25-34": "25–34", "35-44": "35–44", "45-54": "45–54", "55+": "55+", "prefer_not": "Prefer not", "unmatched": "Unmatched"}
    women_colors = {"18-24": "#F4B183", "25-34": "#ED7D31", "35-44": "#D96700", "45-54": "#B84A00", "55+": "#843C0C", "prefer_not": "#F7D3B3"}
    men_colors = {"18-24": "#9DC3E6", "25-34": "#5B9BD5", "35-44": "#2F75B5", "45-54": "#087FB8", "55+": "#1F4E79", "prefer_not": "#C7D8EA"}
    categories = [("woman", age) for age in age_order[:-1]] + [("man", age) for age in age_order[:-1]] + [("unmatched", "unmatched")]
    counts = {(gender, age): [0] * (len(bins) - 1) for gender, age in categories}
    for record in records:
        score = float(record["sus"])
        index = min(max(int(score // 10), 0), len(bins) - 2)
        key = (str(record["gender"]), str(record["age_group"]))
        if key not in counts:
            key = ("unmatched", "unmatched")
        counts[key][index] += 1
    bottoms = [0] * (len(bins) - 1)
    for gender, age in categories:
        heights = counts[(gender, age)]
        if not any(heights):
            continue
        color = "#8A8A8A" if gender == "unmatched" else (women_colors[age] if gender == "woman" else men_colors[age])
        axis.bar(bins[:-1], heights, width=9.5, align="edge", bottom=bottoms, color=color, edgecolor="white", linewidth=0.7, zorder=2)
        bottoms = [bottom + height for bottom, height in zip(bottoms, heights)]
    mean = float(user_summary["sus"]["mean"])
    axis.axvline(68, color="#D96700", linewidth=1.8, linestyle=(0, (4, 3)), zorder=1)
    axis.axvline(mean, color="#222222", linewidth=2.0, zorder=2)
    upper = max(bottoms + [1])
    axis.text(66.5, upper * 0.96, "68", color="#D96700", fontsize=9, fontweight="bold", ha="right", va="top")
    axis.text(0.99, 1.08, f"Mean {mean:.1f}", transform=axis.transAxes, color="#222222", fontsize=10, fontweight="bold", ha="right", va="bottom")
    axis.set_xlim(0, 105)
    axis.set_xticks([0, 20, 40, 60, 80, 100])
    axis.set_xlabel("SUS score", fontsize=10)
    axis.set_ylabel("n", fontsize=10)
    axis.set_title(f"SUS by age and gender (n = {user_summary['n']})", loc="left", fontsize=12, fontweight="bold", pad=12)
    _style_single_axis(axis)
    axis.spines["left"].set_visible(True)
    axis.spines["left"].set_color("#A5A5A5")
    axis.tick_params(axis="y", length=3)
    gender_counts = demographic_summary.get("genders", {})
    legend = axis.legend(
        handles=[
            Patch(facecolor="#087FB8", edgecolor="none", label=f"Men (n={gender_counts.get('man', 0)})"),
            Patch(facecolor="#D96700", edgecolor="none", label=f"Women (n={gender_counts.get('woman', 0)})"),
            Patch(facecolor="#8A8A8A", edgecolor="none", label="Unmatched"),
        ],
        frameon=False,
        loc="lower right",
        fontsize=8,
        ncol=3,
        handletextpad=0.4,
        columnspacing=0.8,
    )
    for text in legend.get_texts():
        text.set_fontweight("bold")
    figure.subplots_adjust(left=0.25, right=0.97, bottom=0.18, top=0.80)
    return figure


def build_user_likert_figure(user_summary: Mapping[str, object]):
    """Build a 100% stacked Likert chart. Every bar starts at 0% so the axis is not diverging."""
    import matplotlib.pyplot as plt

    items = list(user_summary["experience"])
    labels = [str(item["label"]) for item in items]
    distributions = []
    means = []
    for item in items:
        values = [int(round(float(value))) for value in item["values"]]
        distributions.append([100.0 * values.count(score) / len(values) for score in range(1, 8)])
        means.append(float(item["mean"]))

    colors = ["#B84A00", "#D96700", "#F1A35B", "#D7D7D7", "#91C5E0", "#3F9BC8", "#087FB8"]
    y_values = list(range(len(items)))
    figure = plt.figure(figsize=(5.3, 6.0), dpi=180, facecolor="white")
    grid = figure.add_gridspec(
        1, 2, width_ratios=[1.0, 0.22], wspace=0.05, left=0.42, right=0.98, bottom=0.20, top=0.84
    )
    axis = figure.add_subplot(grid[0, 0])
    axis_mean = figure.add_subplot(grid[0, 1], sharey=axis)
    lefts = [0.0] * len(items)
    for category in range(7):
        widths = [row[category] for row in distributions]
        axis.barh(
            y_values,
            widths,
            left=lefts,
            height=0.68,
            color=colors[category],
            edgecolor="white",
            linewidth=0.7,
            label=str(category + 1),
            zorder=2,
        )
        lefts = [left + width for left, width in zip(lefts, widths)]

    axis.set_yticks(y_values)
    axis.set_yticklabels(labels)
    axis.invert_yaxis()
    axis.set_xlim(0, 100)
    axis.set_xticks([0, 25, 50, 75, 100])
    axis.set_xticklabels(["0%", "25%", "50%", "75%", "100%"])
    axis.set_xlabel(f"Share of responses (1–7, n = {user_summary['n']})", fontsize=11)
    figure.suptitle("(a) Post-system Experience Ratings", x=0.02, ha="left", fontsize=13, fontweight="bold", y=0.98)
    _style_single_axis(axis)
    axis.legend(
        title="Rating",
        ncol=7,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.12),
        frameon=False,
        fontsize=9,
        title_fontsize=9,
        handlelength=1.3,
        columnspacing=1.0,
    )
    for text in axis.get_legend().get_texts():
        text.set_fontweight("bold")
    axis.get_legend().get_title().set_fontweight("bold")

    axis_mean.set_xlim(0, 1)
    axis_mean.set_xticks([])
    axis_mean.set_xlabel("Mean", fontsize=11, fontweight="bold")
    axis_mean.tick_params(axis="y", length=0, labelleft=False)
    axis_mean.set_facecolor("white")
    for spine in axis_mean.spines.values():
        spine.set_visible(False)
    for y, mean in zip(y_values, means):
        axis_mean.text(0.5, y, f"{mean:.2f}", ha="center", va="center", fontsize=10, fontweight="bold", color="#222222")
    return figure


def build_expert_distribution_figure(expert_summary: Mapping[str, object]):
    """Build standalone horizontal boxplots for expert dimension scores."""
    import matplotlib.pyplot as plt
    import textwrap

    dimensions = list(expert_summary["dimensions"])
    labels = [textwrap.fill(str(item["name"]), width=25) for item in dimensions]
    values = [[float(value) for value in item["case_values"]] for item in dimensions]
    means = [float(item["mean"]) for item in dimensions]
    figure, axis = plt.subplots(figsize=(5.3, 4.5), dpi=180, facecolor="white")
    axis.boxplot(
        values,
        orientation="horizontal",
        tick_labels=labels,
        widths=0.52,
        showfliers=False,
        patch_artist=True,
        boxprops={"facecolor": "#91C5E0", "edgecolor": "#087FB8", "linewidth": 1.3},
        whiskerprops={"color": "#087FB8", "linewidth": 1.3},
        capprops={"color": "#087FB8", "linewidth": 1.3},
        medianprops={"color": "#222222", "linewidth": 1.5},
        showmeans=True,
        meanprops={"marker": "D", "markerfacecolor": "#D96700", "markeredgecolor": "white", "markersize": 6.5},
    )
    for position, mean in enumerate(means, 1):
        axis.text(
            mean,
            position - 0.34,
            f"{mean:.2f}",
            ha="center",
            va="bottom",
            fontsize=9.5,
            color="#222222",
            fontweight="bold",
        )
    axis.invert_yaxis()
    axis.set_xlim(1, 7)
    axis.set_xticks(range(1, 8))
    axis.set_xlabel("Rating (1–7)", fontsize=11)
    axis.set_title("Expert Pattern Ratings", loc="left", fontsize=15, fontweight="bold", pad=14)
    _style_single_axis(axis)
    figure.subplots_adjust(left=0.42, right=0.97, bottom=0.17, top=0.82)
    return figure


def render_separate_figures(
    user_summary: Mapping[str, object],
    expert_summary: Mapping[str, object],
    output_directory: Path | str,
    demographic_summary: Mapping[str, object] | None = None,
) -> dict[str, Path]:
    """Render three standalone 300-dpi PNGs for manual composition."""
    import matplotlib.pyplot as plt

    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    figures = {
        "sus": build_sus_distribution_figure(user_summary),
        "user_likert": build_user_likert_figure(user_summary),
        "expert_boxplot": build_expert_distribution_figure(expert_summary),
    }
    if demographic_summary is not None:
        figures["sus_demographics"] = build_sus_demographics_figure(user_summary, demographic_summary)
    outputs = {}
    for name, figure in figures.items():
        path = output_directory / f"{name}.png"
        figure.savefig(path, dpi=300, facecolor="white")
        plt.close(figure)
        outputs[name] = path
    return outputs


def render_figure(user_summary: Mapping[str, object], expert_summary: Mapping[str, object], output_stem: Path | str):
    """Render the publication figure as a 300-dpi PNG and vector PDF."""
    import matplotlib.pyplot as plt

    output_stem = Path(output_stem)
    output_stem.parent.mkdir(parents=True, exist_ok=True)
    png_path = output_stem.with_suffix(".png")
    pdf_path = output_stem.with_suffix(".pdf")
    figure = build_figure(user_summary, expert_summary)
    figure.savefig(png_path, dpi=300, facecolor="white", bbox_inches="tight", pad_inches=0.10)
    figure.savefig(pdf_path, facecolor="white", bbox_inches="tight", pad_inches=0.10)
    plt.close(figure)
    return png_path, pdf_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-db", type=Path, required=True)
    parser.add_argument("--expert-dir", type=Path, required=True)
    parser.add_argument("--output-stem", type=Path, required=True)
    parser.add_argument("--separate-output-dir", type=Path)
    parser.add_argument("--summary-json", type=Path)
    args = parser.parse_args()

    user_results = summarize_user_database(args.user_db)
    demographic_results = summarize_demographics(args.user_db)
    expert_results = summarize_expert_reviews(sorted(args.expert_dir.glob("expert_*.json")))
    outputs = render_figure(user_results, expert_results, args.output_stem)
    separate_outputs = (
        render_separate_figures(user_results, expert_results, args.separate_output_dir, demographic_results)
        if args.separate_output_dir
        else {}
    )
    if args.summary_json:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        args.summary_json.write_text(
            json.dumps({"user": user_results, "expert": expert_results}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    print(
        json.dumps(
            {
                "png": str(outputs[0]),
                "pdf": str(outputs[1]),
                "demographics": demographic_results,
                "separate": {name: str(path) for name, path in separate_outputs.items()},
            },
            ensure_ascii=False,
        )
    )
