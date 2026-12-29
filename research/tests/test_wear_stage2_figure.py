import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from reports.wear_stage2_figure import load_wear_responses


class WearStage2FigureTests(unittest.TestCase):
    def test_load_wear_responses_reports_submitted_and_missing_participants(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "study.sqlite3"
            connection = sqlite3.connect(database_path)
            connection.executescript(
                """
                CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE);
                CREATE TABLE responses (
                    user_id INTEGER NOT NULL,
                    stage TEXT NOT NULL,
                    answers_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT,
                    submitted_at TEXT
                );
                INSERT INTO users (id, username) VALUES (1, 'P07'), (2, 'P16');
                """
            )
            answers = {
                "preferred_round": "r2",
                "reuse_system": "7",
                "recommend_system": "6",
            }
            for round_id, overall in (("r1", 6), ("r2", 9)):
                answers[f"{round_id}_overall_score"] = str(overall)
                for index in range(1, 5):
                    answers[f"{round_id}_outcome_{index}"] = str(index + 2)
                for field in (
                    "fit_neck",
                    "fit_shoulder",
                    "fit_chest",
                    "fit_waist",
                    "fit_hem",
                    "fit_arm",
                    "fit_cuff",
                    "length_body",
                    "length_sleeve",
                ):
                    answers[f"{round_id}_{field}"] = "0"
            connection.execute(
                "INSERT INTO responses VALUES (?, 'wear', ?, 'submitted', ?, ?)",
                (1, json.dumps(answers), "2026-09-06 07:29:25", "2026-09-06 07:29:25"),
            )
            connection.commit()
            connection.close()

            summary = load_wear_responses(database_path, ["P07", "P16"])

        self.assertEqual(summary["submitted_participants"], ["P07"])
        self.assertEqual(summary["missing_participants"], ["P16"])
        self.assertEqual(summary["overall_means"], {"r1": 6.0, "r2": 9.0})
        self.assertEqual(summary["preference_counts"]["r2"], 1)


if __name__ == "__main__":
    unittest.main()
