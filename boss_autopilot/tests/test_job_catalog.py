from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from boss_autopilot.analysis_store import AnalysisStore
from boss_autopilot.config import load_config
from boss_autopilot.job_catalog import load_job_catalog
from boss_autopilot.web_console import STATE, generate_selected_greetings, selected_items


class JobCatalogTest(unittest.TestCase):
    def make_config(self, root: Path) -> dict:
        config = load_config()
        config["analysis_db_path"] = str(root / "analysis.db")
        config["artifact_paths"] = dict(config["artifact_paths"])
        config["artifact_paths"]["job_scan"] = str(root / "missing-scan.json")
        return config

    def test_loads_previous_complete_jd_without_a_new_scan(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = self.make_config(root)
            store = AnalysisStore(config["analysis_db_path"])
            try:
                store.upsert_complete_jobs(
                    [
                        {
                            "job_id": "history-1",
                            "company": "历史公司",
                            "title": "AI 产品实习生",
                            "raw_text": "岗位职责：负责 AI 产品需求分析与用户反馈。",
                            "quality": {"complete_jd": True},
                            "screening": {
                                "decision": "apply",
                                "match_score": 88,
                                "match_level": "high",
                            },
                        }
                    ]
                )
            finally:
                store.close()

            jobs = load_job_catalog(config)

            self.assertEqual([job["job_id"] for job in jobs], ["history-1"])
            self.assertEqual(jobs[0]["raw_text"], "岗位职责：负责 AI 产品需求分析与用户反馈。")
            self.assertEqual(jobs[0]["catalog_source"], "history")
            self.assertEqual(load_job_catalog(config, jobs)[0]["catalog_source"], "history")

    def test_selects_historical_jd_and_generates_greeting_without_scan(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = self.make_config(Path(directory))
            store = AnalysisStore(config["analysis_db_path"])
            try:
                store.upsert_complete_jobs(
                    [
                        {
                            "job_id": "history-2",
                            "company": "历史公司",
                            "title": "Agent 产品实习生",
                            "raw_text": "岗位职责：负责 Agent 知识库、Prompt 流程和用户反馈迭代。",
                            "quality": {"complete_jd": True},
                            "screening": {
                                "decision": "apply",
                                "match_score": 90,
                                "match_level": "high",
                            },
                        }
                    ]
                )
            finally:
                store.close()

            with STATE.lock:
                STATE.jobs = []
                STATE.selected = []
            with patch("boss_autopilot.web_console.load_config", return_value=config):
                selected = selected_items(["history-2"])
                generated = generate_selected_greetings()

            self.assertEqual(len(selected), 1)
            self.assertEqual(generated[0]["job_id"], "history-2")
            self.assertIn("能力证据", generated[0]["greeting"])


if __name__ == "__main__":
    unittest.main()
