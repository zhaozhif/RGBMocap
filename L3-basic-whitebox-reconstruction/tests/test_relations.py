"""Run with python tests/test_relations.py. Fixtures are synthetic unit examples."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from audit_relations import audit


def examples():
    return {"events": [
        {"id": "support", "kind": "support", "frames": [10, 11, 12, 13],
         "expected": {"contact": "planted", "background": [[0, 5], [1, 5], [2, 5], [3, 5]]},
         "actual": {"world": [[0, 0, 0]] * 4, "background": [[10, 2], [11, 2], [12, 2], [13, 2]]},
         "tolerance": {"world": 0.01, "background": 0.5}},
        {"id": "travel", "kind": "travel", "frames": [20, 21, 22, 23, 24],
         "expected": {"min_net": 1}, "actual": {"progress": [0, 0.5, 0.8, 0.8, 1]},
         "tolerance": {"backtrack": 0.1}},
        {"id": "cross", "kind": "crossing", "frames": [30, 31],
         "expected": {"front": "lead"},
         "actual": {"depth_gap": [1, 0.9], "overlap_px": [12, 5], "owner": ["lead", "lead"]},
         "tolerance": {"depth": 0.01}}
    ]}


class TestRelations(unittest.TestCase):
    def check_failure(self, data, key, frame):
        report = audit(data)
        self.assertFalse(report["passed"])
        issues = [i for ev in report["events"] for i in ev["issues"]]
        self.assertIn((key, frame), [(i["check"], i["frame"]) for i in issues])

    def test_good(self):
        self.assertTrue(audit(examples())["passed"])

    def test_planted_foot_drifts_against_background(self):
        data = examples()
        actual = data["events"][0]["actual"]
        actual["world"][2] = [0.1, 0, 0]
        actual["background"][2] = [15, 2]
        self.check_failure(data, "support.world", 12)
        self.check_failure(data, "support.background", 12)

    def test_contact_mode(self):
        for mode in ("sliding", "uncertain"):
            data = examples()
            event = data["events"][0]
            event["expected"]["contact"] = mode
            event["actual"]["world"][2] = [1, 0, 0]
            self.assertTrue(audit(data)["passed"])
            del event["actual"]["world"]
            self.assertTrue(audit(data)["passed"])
            event["actual"]["background"][2] = [20, 2]
            self.check_failure(data, "support.background", 12)

    def test_calibrated_slide(self):
        data = examples()
        event = data["events"][0]
        event["expected"].update(contact="sliding", world=[[i, 0] for i in range(4)])
        event["actual"]["world"] = [[i + 8, 0] for i in range(4)]
        self.assertTrue(audit(data)["passed"])
        event["actual"]["world"][2] = [9, 0]
        self.check_failure(data, "support.world", 12)

    def test_multiframe_retreat_and_net(self):
        data = examples()
        data["events"][1]["actual"]["progress"] = [0, 1, 0.94, 0.88, 1.1]
        self.check_failure(data, "travel.backtrack", 23)
        data["events"][1]["actual"]["progress"] = [0, 0, 0, 0, 0]
        self.check_failure(data, "travel.net", 24)

    def test_wrong_occluding_character_and_missing_overlap(self):
        data = examples()
        actual = data["events"][2]["actual"]
        actual["depth_gap"][1] = -0.9
        self.check_failure(data, "crossing.depth", 31)
        actual["depth_gap"][1] = 0.9
        actual["owner"][1] = "rear"
        self.check_failure(data, "crossing.owner", 31)
        actual["owner"][1] = "lead"
        actual["overlap_px"][1] = 0
        self.check_failure(data, "crossing.overlap", 31)

    def test_missed_onset_still_checks_later_overlap(self):
        data = examples()
        event = data["events"][2]
        event["actual"] = {"depth_gap": [None, 1], "overlap_px": [0, 5], "owner": [None, "rear"]}
        self.check_failure(data, "crossing.overlap", 30)
        self.check_failure(data, "crossing.owner", 31)

    def test_missing_frames_and_evidence(self):
        data = examples()
        data["events"][1]["frames"] = [20, 22, 23, 24]
        self.check_failure(data, "frames", 21)
        data["events"][2]["actual"]["owner"].pop()
        self.check_failure(data, "actual.owner", 31)
        del data["events"][0]["actual"]["world"]
        self.check_failure(data, "actual.world", 10)
        self.assertFalse(audit({"events": []})["passed"])

    def test_invalid_numeric_sample(self):
        for value in (None, False, float("nan"), float("inf"), "0.2"):
            data = examples()
            data["events"][1]["actual"]["progress"][3] = value
            self.check_failure(data, "actual.progress", 23)

    def test_cli_exit_status_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.json"
            output = Path(tmp) / "report.json"
            command = [sys.executable, str(SCRIPTS / "audit_relations.py"), str(source),
                       "--output", str(output)]
            for good in (True, False):
                source.write_text(json.dumps(examples()) if good else "{", encoding="utf-8")
                run = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0 if good else 1)
                self.assertEqual(json.loads(run.stdout), json.loads(output.read_text()))
                self.assertEqual(json.loads(run.stdout)["passed"], good)


if __name__ == "__main__":
    unittest.main()
