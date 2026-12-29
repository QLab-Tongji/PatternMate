import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "reports"))

import evaluation_results_figure  # noqa: E402
from evaluation_results_figure import (  # noqa: E402
    calculate_sus,
    mean_ci95,
    render_figure,
    summarize_expert_reviews,
    summarize_user_database,
)


class EvaluationResultsTests(unittest.TestCase):
    @staticmethod
    def _figure_summaries():
        user_summary = {
            "n": 3,
            "as_of": "2026-09-03",
            "sus": {
                "values": [60.0, 75.0, 90.0],
                "mean": 75.0,
                "sd": 15.0,
                "median": 75.0,
                "range": [60.0, 90.0],
                "ci95": [37.7, 100.0],
            },
            "experience": [
                {
                    "id": f"experience_{index}",
                    "label": f"Experience item {index}",
                    "values": [4.0, 5.0, 6.0],
                    "mean": 5.0,
                    "ci95": [2.5, 7.0],
                }
                for index in range(1, 11)
            ],
        }
        expert_summary = {
            "n_cases": 3,
            "n_experts": 2,
            "included_experts": ["expert_a", "expert_b"],
            "excluded_experts": {"expert_c": "1/12 items completed"},
            "as_of": "2026-09-03T00:00:00Z",
            "dimensions": [
                {
                    "id": f"d{index}",
                    "name": f"Expert dimension {index}",
                    "case_values": [4.0, 5.0, 6.0],
                    "mean": 5.0,
                    "sd": 1.0,
                    "median": 5.0,
                    "ci95": [2.5, 7.0],
                }
                for index in range(1, 7)
            ],
        }
        return user_summary, expert_summary

    def test_calculate_sus_applies_odd_even_scoring(self):
        best = {f"sus_{i}": 5 if i % 2 else 1 for i in range(1, 11)}
        worst = {f"sus_{i}": 1 if i % 2 else 5 for i in range(1, 11)}

        self.assertEqual(calculate_sus(best), 100.0)
        self.assertEqual(calculate_sus(worst), 0.0)

    def test_calculate_sus_rejects_incomplete_responses(self):
        with self.assertRaisesRegex(ValueError, "10 SUS items"):
            calculate_sus({"sus_1": "5"})

    def test_mean_ci95_is_zero_width_for_identical_values(self):
        self.assertEqual(mean_ci95([4.0, 4.0, 4.0]), (4.0, 4.0, 4.0))

    def test_user_summary_recomputes_sus_and_experience_means(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "study.sqlite3"
            connection = sqlite3.connect(database)
            connection.execute(
                "CREATE TABLE responses (stage TEXT, answers_json TEXT, status TEXT, updated_at TEXT)"
            )
            response_a = {f"sus_{i}": 5 if i % 2 else 1 for i in range(1, 11)}
            response_b = {f"sus_{i}": 1 if i % 2 else 5 for i in range(1, 11)}
            response_a.update({f"experience_{i}": 7 for i in range(1, 11)})
            response_b.update({f"experience_{i}": 3 for i in range(1, 11)})
            connection.executemany(
                "INSERT INTO responses VALUES ('post_system', ?, 'submitted', ?)",
                [(json.dumps(response_a), "2026-09-01"), (json.dumps(response_b), "2026-09-02")],
            )
            connection.commit()
            connection.close()

            summary = summarize_user_database(database)

        self.assertEqual(summary["n"], 2)
        self.assertEqual(summary["sus"]["values"], [100.0, 0.0])
        self.assertEqual(summary["sus"]["mean"], 50.0)
        self.assertEqual(summary["experience"][0]["mean"], 5.0)
        self.assertEqual(summary["as_of"], "2026-09-02")

    def test_expert_summary_excludes_incomplete_raters_and_averages_by_case(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp_path = Path(directory)
            cases = ["P01", "P02"]
            complete_a = {
                "P01": {"scores": {"1.1": "7", "1.2": "5"}},
                "P02": {"scores": {"1.1": "5", "1.2": "3"}},
            }
            complete_b = {
                "P01": {"scores": {"1.1": "5", "1.2": "3"}},
                "P02": {"scores": {"1.1": "3", "1.2": "1"}},
            }
            incomplete = {
                "P01": {"scores": {"1.1": "1"}},
                "P02": {"scores": {}},
            }
            for name, state in (
                ("expert_a", complete_a),
                ("expert_b", complete_b),
                ("expert_c", incomplete),
            ):
                (tmp_path / f"{name}.json").write_text(
                    json.dumps(
                        {"expert": name, "updated_at": "2026-09-03T00:00:00Z", "state": state}
                    ),
                    encoding="utf-8",
                )

            summary = summarize_expert_reviews(
                sorted(tmp_path.glob("expert_*.json")),
                expected_cases=cases,
                dimensions=[{"id": "d1", "name": "Dimension 1", "items": ["1.1", "1.2"]}],
            )

        self.assertEqual(summary["included_experts"], ["expert_a", "expert_b"])
        self.assertEqual(summary["excluded_experts"], {"expert_c": "1/4 items completed"})
        self.assertEqual(summary["dimensions"][0]["case_values"], [5.0, 3.0])
        self.assertEqual(summary["dimensions"][0]["mean"], 4.0)
        self.assertEqual(summary["n_cases"], 2)

    def test_render_figure_writes_png_and_pdf(self):
        user_summary, expert_summary = self._figure_summaries()

        with tempfile.TemporaryDirectory() as directory:
            output_stem = Path(directory) / "evaluation-results"
            png_path, pdf_path = render_figure(user_summary, expert_summary, output_stem)

            self.assertGreater(png_path.stat().st_size, 10_000)
            self.assertEqual(pdf_path.read_bytes()[:4], b"%PDF")

    def test_build_figure_uses_reference_style_two_row_bar_layout(self):
        user_summary, expert_summary = self._figure_summaries()
        self.assertTrue(
            hasattr(evaluation_results_figure, "build_figure"),
            "figure builder is required for structural chart QA",
        )

        figure = evaluation_results_figure.build_figure(user_summary, expert_summary)
        try:
            self.assertEqual(len(figure.axes), 3)
            panel_a, panel_b, panel_c = figure.axes
            self.assertEqual(figure.get_facecolor(), (0.9686274509803922,) * 3 + (1.0,))
            self.assertAlmostEqual(panel_a.get_position().y0, panel_b.get_position().y0, places=2)
            self.assertGreater(panel_a.get_position().y0, panel_c.get_position().y0)
            self.assertGreater(panel_c.get_position().width, panel_b.get_position().width)
            self.assertEqual([len(axis.patches) for axis in figure.axes], [1, 10, 6])
            visible_text = " ".join(text.get_text() for text in figure.texts)
            self.assertNotIn("School-server snapshot", visible_text)
            self.assertNotIn("Incomplete expert questionnaires", visible_text)
        finally:
            import matplotlib.pyplot as plt

            plt.close(figure)

    def test_build_separate_figures_uses_distribution_likert_and_boxplot_views(self):
        user_summary, expert_summary = self._figure_summaries()
        for function_name in (
            "build_sus_distribution_figure",
            "build_user_likert_figure",
            "build_expert_distribution_figure",
        ):
            self.assertTrue(hasattr(evaluation_results_figure, function_name), function_name)

        figures = (
            evaluation_results_figure.build_sus_distribution_figure(user_summary),
            evaluation_results_figure.build_user_likert_figure(user_summary),
            evaluation_results_figure.build_expert_distribution_figure(expert_summary),
        )
        try:
            sus_axis = figures[0].axes[0]
            likert_axis = figures[1].axes[0]
            expert_axis = figures[2].axes[0]
            self.assertGreater(len(sus_axis.patches), 0)
            self.assertEqual(len(likert_axis.patches), 70)
            self.assertEqual(likert_axis.get_xlim()[0], 0)
            self.assertEqual(likert_axis.get_xlim()[1], 100)
            self.assertEqual(len(expert_axis.get_yticklabels()), 6)
        finally:
            import matplotlib.pyplot as plt

            for figure in figures:
                plt.close(figure)

    def test_render_separate_figures_targets_reference_width_and_bold_labels(self):
        user_summary, expert_summary = self._figure_summaries()
        self.assertTrue(hasattr(evaluation_results_figure, "render_separate_figures"))

        with tempfile.TemporaryDirectory() as directory:
            outputs = evaluation_results_figure.render_separate_figures(user_summary, expert_summary, directory)
            for path in outputs.values():
                from PIL import Image

                with Image.open(path) as image:
                    self.assertGreaterEqual(image.width, 1550)
                    self.assertLessEqual(image.width, 1620)
            figure = evaluation_results_figure.build_user_likert_figure(user_summary)
            try:
                self.assertTrue(all(label.get_fontweight() == "bold" for label in figure.axes[0].get_yticklabels()))
            finally:
                import matplotlib.pyplot as plt

                plt.close(figure)

    def test_expert_mean_labels_are_above_box_rows(self):
        _, expert_summary = self._figure_summaries()
        figure = evaluation_results_figure.build_expert_distribution_figure(expert_summary)
        try:
            value_labels = [text for text in figure.axes[0].texts if text.get_text() == "5.00"]
            self.assertEqual(len(value_labels), 6)
            self.assertTrue(all(text.get_position()[1] < index + 1 for index, text in enumerate(value_labels)))
        finally:
            import matplotlib.pyplot as plt

            plt.close(figure)

    def test_sus_mean_label_is_outside_histogram_area(self):
        user_summary, _ = self._figure_summaries()
        figure = evaluation_results_figure.build_sus_distribution_figure(user_summary)
        try:
            axis = figure.axes[0]
            mean_labels = [text for text in axis.texts if text.get_text() == "Mean 75.0"]
            self.assertEqual(len(mean_labels), 1)
            self.assertIs(mean_labels[0].get_transform(), axis.transAxes)
            self.assertGreater(mean_labels[0].get_position()[1], 1.0)
        finally:
            import matplotlib.pyplot as plt

            plt.close(figure)

    def test_summarize_demographics_pairs_pre_and_post_system_records(self):
        self.assertTrue(hasattr(evaluation_results_figure, "summarize_demographics"))
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "study.sqlite3"
            connection = sqlite3.connect(database)
            connection.execute(
                "CREATE TABLE responses (user_id INTEGER, stage TEXT, answers_json TEXT, status TEXT)"
            )
            rows = [
                (1, "pre", {"age_group": "18-24", "gender": "woman"}),
                (1, "post_system", {f"sus_{index}": (5 if index % 2 else 1) for index in range(1, 11)}),
                (2, "pre", {"age_group": "45-54", "gender": "man"}),
                (2, "post_system", {f"sus_{index}": (1 if index % 2 else 5) for index in range(1, 11)}),
                (3, "pre", {"age_group": "55+", "gender": ""}),
                (3, "post_system", {f"sus_{index}": (5 if index % 2 else 1) for index in range(1, 11)}),
                (4, "pre", {"age_group": "18-24", "gender": "woman"}),
            ]
            connection.executemany(
                "INSERT INTO responses VALUES (?, ?, ?, 'submitted')",
                [(user_id, stage, json.dumps(answers)) for user_id, stage, answers in rows],
            )
            connection.commit()
            connection.close()

            summary = evaluation_results_figure.summarize_demographics(database)

        self.assertEqual(summary["n_paired"], 2)
        self.assertEqual(summary["age_groups"], {"18-24": 1, "45-54": 1})
        self.assertEqual(summary["genders"], {"woman": 1, "man": 1})

    def test_build_sus_demographics_figure_combines_sus_age_and_gender(self):
        user_summary, _ = self._figure_summaries()
        demographic_summary = {
            "n_paired": 2,
            "age_groups": {"18-24": 1, "45-54": 1},
            "genders": {"woman": 1, "man": 1},
            "records": [
                {"sus": 60.0, "age_group": "18-24", "gender": "woman"},
                {"sus": 60.0, "age_group": "45-54", "gender": "man"},
            ],
        }
        self.assertTrue(hasattr(evaluation_results_figure, "build_sus_demographics_figure"))
        figure = evaluation_results_figure.build_sus_demographics_figure(user_summary, demographic_summary)
        try:
            self.assertEqual(len(figure.axes), 1)
            self.assertGreaterEqual(len(figure.axes[0].patches), 2)
            colors = {tuple(patch.get_facecolor()[:3]) for patch in figure.axes[0].patches if patch.get_height() > 0}
            self.assertGreaterEqual(len(colors), 2)
            self.assertGreater(len(figure.axes[0].get_yticklabels()), 0)
        finally:
            import matplotlib.pyplot as plt

            plt.close(figure)


if __name__ == "__main__":
    unittest.main()
