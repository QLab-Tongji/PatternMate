#!/usr/bin/env python3
"""Summarize and visualize the phase-two garment wear questionnaire."""

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
from pathlib import Path
from typing import Mapping, Sequence


OUTCOME_FIELDS = [
    ("outcome_1", "Body fit"),
    ("outcome_2", "Comfort"),
    ("outcome_3", "Design fidelity"),
    ("outcome_4", "Daily wear intention"),
]

FIT_FIELDS = [
    ("fit_neck", "Neck"),
    ("fit_shoulder", "Shoulder"),
    ("fit_chest", "Chest"),
    ("fit_waist", "Waist"),
    ("fit_hem", "Hem"),
    ("fit_arm", "Upper arm"),
    ("fit_cuff", "Cuff"),
    ("length_body", "Body length"),
    ("length_sleeve", "Sleeve length"),
]

ROUND_COLORS = {"r1": "#AEB8C2", "r2": "#087FB8"}
INK = "#222222"
GRID = "#D9DEE3"


def _as_number(answers: Mapping[str, object], key: str, low: float, high: float) -> float:
    try:
        value = float(answers[key])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"missing or invalid score: {key}") from error
    if not low <= value <= high:
        raise ValueError(f"score outside {low:g}-{high:g}: {key}={value:g}")
    return value


def load_wear_responses(database_path: Path | str, participants: Sequence[str]) -> dict:
    """Load submitted wear responses and validate the numeric scoring fields."""
    requested = [participant.upper() for participant in participants]
    connection = sqlite3.connect(str(database_path))
    try:
        placeholders = ",".join("?" for _ in requested)
        rows = connection.execute(
            "SELECT u.username, r.status, r.answers_json, r.updated_at, r.submitted_at "
            "FROM users u LEFT JOIN responses r "
            "ON r.user_id = u.id AND r.stage = 'wear' "
            f"WHERE upper(u.username) IN ({placeholders}) ORDER BY u.username",
            requested,
        ).fetchall()
    finally:
        connection.close()

    by_username = {str(row[0]).upper(): row for row in rows}
    submitted = []
    missing = []
    incomplete = []
    for username in requested:
        row = by_username.get(username)
        if row is None or row[1] is None:
            missing.append(username)
            continue
        if row[1] != "submitted":
            incomplete.append(username)
            continue

        answers = json.loads(row[2])
        record = {
            "participant": username,
            "submitted_at": row[4] or row[3],
            "preferred_round": answers.get("preferred_round"),
            "reuse_system": _as_number(answers, "reuse_system", 1, 7),
            "recommend_system": _as_number(answers, "recommend_system", 1, 7),
            "rounds": {},
        }
        for round_id in ("r1", "r2"):
            record["rounds"][round_id] = {
                "overall": _as_number(answers, f"{round_id}_overall_score", 0, 10),
                "outcomes": {
                    label: _as_number(answers, f"{round_id}_{field}", 1, 7)
                    for field, label in OUTCOME_FIELDS
                },
                "fit": {
                    label: _as_number(answers, f"{round_id}_{field}", -3, 3)
                    for field, label in FIT_FIELDS
                },
            }
        submitted.append(record)

    if not submitted:
        raise ValueError("none of the requested participants has a submitted wear response")

    def round_mean(round_id: str, field: str) -> float:
        return statistics.mean(record["rounds"][round_id][field] for record in submitted)

    outcome_means = {
        label: {
            round_id: statistics.mean(
                record["rounds"][round_id]["outcomes"][label] for record in submitted
            )
            for round_id in ("r1", "r2")
        }
        for _, label in OUTCOME_FIELDS
    }
    fit_means = {
        label: {
            round_id: statistics.mean(
                record["rounds"][round_id]["fit"][label] for record in submitted
            )
            for round_id in ("r1", "r2")
        }
        for _, label in FIT_FIELDS
    }
    return {
        "requested_participants": requested,
        "submitted_participants": [record["participant"] for record in submitted],
        "missing_participants": missing,
        "incomplete_participants": incomplete,
        "n": len(submitted),
        "as_of": max(record["submitted_at"] for record in submitted),
        "records": submitted,
        "overall_means": {round_id: round_mean(round_id, "overall") for round_id in ("r1", "r2")},
        "outcome_means": outcome_means,
        "fit_means": fit_means,
        "preference_counts": {
            option: sum(record["preferred_round"] == option for record in submitted)
            for option in ("r1", "r2", "same")
        },
        "reuse_mean": statistics.mean(record["reuse_system"] for record in submitted),
        "recommend_mean": statistics.mean(record["recommend_system"] for record in submitted),
    }


def _style_axis(axis, *, grid_axis: str = "y") -> None:
    axis.set_axisbelow(True)
    axis.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    axis.spines["left"].set_color("#9AA1A8")
    axis.spines["bottom"].set_color("#9AA1A8")
    axis.tick_params(colors="#4A4A4A", labelsize=10)


def _add_title(axis, title: str, subtitle: str) -> None:
    axis.set_title(title, loc="left", fontsize=17, fontweight="bold", color=INK, pad=29)
    axis.text(
        0,
        1.025,
        subtitle,
        transform=axis.transAxes,
        ha="left",
        va="bottom",
        fontsize=9.5,
        color="#555555",
    )


def build_overall_figure(summary: Mapping[str, object]):
    import matplotlib.pyplot as plt
    import numpy as np

    records = summary["records"]
    figure, axis = plt.subplots(figsize=(5.3, 4.2), dpi=180)
    x = np.arange(len(records), dtype=float)
    width = 0.34
    values = {
        round_id: [record["rounds"][round_id]["overall"] for record in records]
        for round_id in ("r1", "r2")
    }
    for offset, round_id, label in ((-width / 2, "r1", "Round 1"), (width / 2, "r2", "Round 2")):
        bars = axis.bar(
            x + offset,
            values[round_id],
            width,
            label=label,
            color=ROUND_COLORS[round_id],
            edgecolor="white",
            linewidth=0.8,
            zorder=3,
        )
        axis.bar_label(bars, fmt="%.0f", padding=3, fontsize=11, fontweight="bold", color=INK)

    axis.set_ylim(0, 10.7)
    axis.set_yticks(range(0, 11, 2))
    axis.set_xticks(x, [record["participant"] for record in records], fontweight="bold")
    axis.set_ylabel("Overall rating (0–10)", fontsize=11, fontweight="bold")
    _style_axis(axis)
    _add_title(
        axis,
        "Overall Wear Rating",
        "Submitted n = {n}  ·  mean {r1:.2f} → {r2:.2f}  ·  all preferred Round 2".format(
            n=summary["n"],
            r1=summary["overall_means"]["r1"],
            r2=summary["overall_means"]["r2"],
        ),
    )
    axis.legend(frameon=False, ncol=2, loc="upper left", bbox_to_anchor=(0, 1.01), fontsize=9.5)
    figure.tight_layout(pad=1.15)
    return figure


def build_outcomes_figure(summary: Mapping[str, object]):
    import matplotlib.pyplot as plt
    import numpy as np

    labels = [label for _, label in OUTCOME_FIELDS]
    y = np.arange(len(labels), dtype=float)
    height = 0.34
    figure, axis = plt.subplots(figsize=(5.3, 4.2), dpi=180)
    for offset, round_id, legend_label in (
        (height / 2, "r1", "Round 1"),
        (-height / 2, "r2", "Round 2"),
    ):
        means = [summary["outcome_means"][label][round_id] for label in labels]
        bars = axis.barh(
            y + offset,
            means,
            height,
            label=legend_label,
            color=ROUND_COLORS[round_id],
            edgecolor="white",
            linewidth=0.8,
            zorder=2,
        )
        axis.bar_label(
            bars,
            labels=[f"{value:.2f}" for value in means],
            padding=4,
            fontsize=10,
            fontweight="bold",
            color=INK,
        )
    axis.set_xlim(0, 7.75)
    axis.set_xticks(range(0, 8))
    axis.set_yticks(y, labels, fontweight="bold")
    axis.invert_yaxis()
    axis.set_xlabel("Agreement (1–7)", fontsize=11, fontweight="bold")
    _style_axis(axis, grid_axis="x")
    _add_title(
        axis,
        "Wear Outcome Ratings",
        f"Submitted n = {summary['n']}  ·  higher is better",
    )
    axis.legend(frameon=False, ncol=2, loc="upper left", bbox_to_anchor=(0, 1.01), fontsize=9.5)
    figure.tight_layout(pad=1.15)
    return figure


def build_fit_figure(summary: Mapping[str, object]):
    import matplotlib.pyplot as plt
    import numpy as np

    labels = [label for _, label in FIT_FIELDS]
    y = np.arange(len(labels), dtype=float)
    figure, axis = plt.subplots(figsize=(5.3, 5.0), dpi=180)
    axis.axvline(0, color=INK, linewidth=1.25, zorder=1)
    for round_id, legend_label, marker, size in (
        ("r1", "Round 1", "o", 52),
        ("r2", "Round 2", "D", 46),
    ):
        means = [summary["fit_means"][label][round_id] for label in labels]
        axis.scatter(
            means,
            y,
            s=size,
            marker=marker,
            color=ROUND_COLORS[round_id],
            edgecolor="white",
            linewidth=0.8,
            label=legend_label,
            zorder=4,
        )
        for index, value in enumerate(means):
            horizontal = 7 if value >= 0 else -7
            alignment = "left" if value >= 0 else "right"
            axis.annotate(
                f"{value:+.2f}" if value else "0.00",
                (value, y[index]),
                xytext=(horizontal, -8 if round_id == "r1" else 8),
                textcoords="offset points",
                ha=alignment,
                va="center",
                fontsize=8.5,
                fontweight="bold",
                color=INK,
            )

    for index, label in enumerate(labels):
        r1_value = summary["fit_means"][label]["r1"]
        r2_value = summary["fit_means"][label]["r2"]
        axis.plot([r1_value, r2_value], [y[index], y[index]], color="#BFC5CA", linewidth=1.1, zorder=2)

    axis.set_xlim(-3.25, 3.25)
    axis.set_xticks(range(-3, 4))
    axis.set_yticks(y, labels, fontweight="bold")
    axis.invert_yaxis()
    axis.set_xlabel("Fit deviation  (− tight/short · 0 ideal · + loose/long)", fontsize=10.5, fontweight="bold")
    _style_axis(axis, grid_axis="x")
    _add_title(
        axis,
        "Local Fit Assessment",
        f"n = {summary['n']}  ·  gray circles: Round 1  ·  blue diamonds: Round 2",
    )
    figure.tight_layout(pad=1.15)
    return figure


def render_figures(summary: Mapping[str, object], output_directory: Path | str) -> dict:
    import matplotlib.pyplot as plt

    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    builders = {
        "overall": build_overall_figure,
        "outcomes": build_outcomes_figure,
        "fit": build_fit_figure,
    }
    outputs = {}
    for name, builder in builders.items():
        figure = builder(summary)
        png_path = output_directory / f"wear_{name}_r1_r2.png"
        pdf_path = output_directory / f"wear_{name}_r1_r2.pdf"
        figure.savefig(png_path, dpi=300, facecolor="white")
        figure.savefig(pdf_path, facecolor="white")
        plt.close(figure)
        outputs[name] = {"png": str(png_path), "pdf": str(pdf_path)}
    return outputs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--summary-json", type=Path, required=True)
    parser.add_argument(
        "--participants",
        nargs="+",
        default=["P06", "P07", "P14", "P16", "P21"],
    )
    args = parser.parse_args()

    summary = load_wear_responses(args.db, args.participants)
    outputs = render_figures(summary, args.output_dir)
    summary["outputs"] = outputs
    args.summary_json.parent.mkdir(parents=True, exist_ok=True)
    args.summary_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
