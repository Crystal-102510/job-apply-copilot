import tempfile
import unittest
from pathlib import Path

from boss_autopilot.application_board import add_followup, application_records
from boss_autopilot.state import StateStore


class ApplicationBoardTest(unittest.TestCase):
    def test_only_confirmed_sends_appear_and_followups_persist(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {"state_path": str(Path(directory) / "state.json")}
            state = StateStore(config["state_path"])
            state.record("preview", "dry_run")
            state.record("confirmed", "verified_sent", {
                "plan_item": {"company": "示例公司", "title": "产品实习"},
                "skipped_parts": ["greeting"],
            })
            records = application_records(config)
            self.assertEqual([record["id"] for record in records], ["confirmed"])
            self.assertEqual(records[0]["stage"], "waiting")

            with self.assertRaises(ValueError):
                add_followup(config, {"job_id": "preview", "stage": "talking", "text": "有回复"})
            add_followup(config, {
                "job_id": "confirmed", "stage": "interview", "text": "视频面试",
                "interview_at": "2026-12-20T02:00:00+00:00",
            })
            add_followup(config, {"job_id": "confirmed", "stage": "talking", "text": "已确认时间"})
            updated = application_records(config)[0]
            self.assertEqual(updated["stage"], "interview")
            self.assertEqual([entry["text"] for entry in updated["events"]], ["视频面试", "已确认时间"])
