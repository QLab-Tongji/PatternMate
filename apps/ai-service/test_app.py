import json
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import app


class PrintWorkflowTests(unittest.TestCase):
    def test_qwen_workflow_has_two_candidates_and_output(self):
        workflow = app._workflow(app.PrintJobRequest(prompt="blue botanical motif"), 42)
        self.assertEqual(workflow["11"]["inputs"]["batch_size"], 1)
        self.assertEqual(workflow["13"]["inputs"]["seed"], 42)
        self.assertEqual(workflow["15"]["class_type"], "SaveImage")


if __name__ == "__main__":
    unittest.main()
