from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from boss_autopilot.analysis_store import AnalysisStore


class AnalysisStoreTest(unittest.TestCase):
    def test_saves_all_complete_jobs_and_upserts_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = AnalysisStore(Path(temp_dir) / "analysis.db")
            try:
                complete = {
                    "job_id": "job-1",
                    "company": "示例科技",
                    "title": "AI 产品实习生",
                    "raw_text": "职位描述：负责 Agent 知识库和用户反馈迭代。" * 4,
                    "quality": {"complete_jd": True},
                    "extracted": {"location": "深圳"},
                    "screening": {
                        "decision": "apply",
                        "match_score": 88,
                        "match_level": "high",
                        "matched_evidence": ["知识库 Agent"],
                        "capability_gaps": [],
                        "required_capabilities": ["Agent / RAG / 知识库"],
                        "score_version": "v1",
                    },
                }
                incomplete = {
                    "job_id": "job-2",
                    "raw_text": "太短",
                    "quality": {"complete_jd": False},
                    "screening": {},
                }
                self.assertEqual(store.upsert_complete_jobs([complete, incomplete]), 1)
                self.assertEqual(store.summary()["total"], 1)

                changed = dict(complete)
                changed["raw_text"] = complete["raw_text"] + " 新增 PRD 要求。"
                self.assertEqual(store.upsert_complete_jobs([changed]), 1)
                rows = store.rows()
                self.assertEqual(len(rows), 1)
                self.assertIn("新增 PRD", rows[0]["raw_text"])
                self.assertEqual(rows[0]["scan_count"], 2)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
