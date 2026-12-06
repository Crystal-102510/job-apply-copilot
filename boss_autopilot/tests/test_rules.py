from __future__ import annotations

import unittest

from boss_autopilot.config import CONFIG
from boss_autopilot.rules import build_outreach_plan, classify_job, generate_greeting, sort_jobs_by_match


class ScreeningRulesTest(unittest.TestCase):
    def test_ai_product_with_five_days_is_apply_or_caution(self) -> None:
        job = {
            "title": "AI 产品实习生",
            "detail_text": "负责 AI 产品需求分析、Agent 知识库和 Prompt 设计。每周到岗5天，双休。",
        }
        result = classify_job(job, CONFIG)
        self.assertIn(result["decision"], {"apply", "caution"})
        self.assertNotIn("skip", result["decision"])

    def test_work_time_does_not_change_decision(self) -> None:
        job = {
            "title": "AI 产品实习生",
            "detail_text": "负责 AI 产品需求分析和智能体产品迭代，需要接受周末轮值安排。",
        }
        result = classify_job(job, CONFIG)
        self.assertNotIn("工作时间不符合要求", "；".join(result["reasons"]))

    def test_location_filter(self) -> None:
        config = dict(CONFIG)
        config["screening"] = dict(CONFIG["screening"])
        config["screening"]["location_screening"] = {
            "enabled": True,
            "allowed": ["深圳"],
            "excluded": [],
            "allow_remote": False,
        }
        result = classify_job({"title": "AI 产品实习生", "detail_text": "工作地点：广州。负责 AI 产品。"}, config)
        self.assertEqual(result["decision"], "skip")
        self.assertIn("工作地点", "；".join(result["reasons"]))

    def test_sales_role_is_skip(self) -> None:
        job = {
            "title": "AI 电话销售",
            "detail_text": "负责电话销售和客户邀约。",
        }
        result = classify_job(job, CONFIG)
        self.assertEqual(result["decision"], "skip")

    def test_luodi_tuijin_does_not_match_ground_promotion(self) -> None:
        job = {
            "title": "AI 产品实习生",
            "detail_text": "负责 AI 产品需求分析、方案设计和落地推进。双休。",
        }
        result = classify_job(job, CONFIG)
        self.assertFalse(any("地推" in reason for reason in result["reasons"]))

    def test_pure_ui_design_is_skip_for_now(self) -> None:
        job = {
            "title": "UI设计实习生",
            "detail_text": "负责界面视觉设计、平面设计和海报输出，熟练使用 Figma。",
        }
        result = classify_job(job, CONFIG)
        self.assertEqual(result["decision"], "skip")

    def test_generate_greeting_is_tailored_from_full_jd(self) -> None:
        job = {
            "title": "Agent 产品实习生",
            "raw_text": "负责 Agent 知识库 Prompt 问答流程，并根据真实用户反馈迭代产品。",
        }
        greeting = generate_greeting(job, CONFIG)
        self.assertIn("（示例）相关项目经验", greeting)
        self.assertIn("能力证据", greeting)

        overseas_greeting = generate_greeting(
            {
                "title": "海外 AI 产品实习生",
                "raw_text": "负责海外市场竞品调研、英文资料分析和订阅转化路径。",
            },
            CONFIG,
        )
        self.assertIn("（示例）相关项目经验", overseas_greeting)
        self.assertNotEqual(greeting, overseas_greeting)

    def test_generate_greeting_uses_user_template_when_configured(self) -> None:
        config = dict(CONFIG)
        config["candidate_profile"] = {"identity": "测试候选人"}
        config["active_target"] = {"name": "AI 产品实习"}
        config["greeting_templates"] = ["您好，我是{identity}，看到{job_title}需要{matched_evidence}，想进一步沟通。"]
        job = {
            "title": "Agent 产品实习生",
            "raw_text": "负责 Agent 知识库 Prompt 问答流程。",
            "screening": {"matched_evidence": ["知识库 Agent"]},
        }
        greeting = generate_greeting(job, config)
        self.assertIn("测试候选人", greeting)
        self.assertIn("Agent 产品实习生", greeting)
        self.assertIn("知识库 Agent", greeting)

    def test_build_outreach_plan_excludes_skip(self) -> None:
        jobs = [
            {"title": "AI 产品实习生", "detail_text": "AI 产品 Agent Prompt 双休"},
            {"title": "电话销售", "detail_text": "销售 单休"},
        ]
        plan = build_outreach_plan(jobs, CONFIG)
        self.assertEqual(len(plan), 1)

    def test_match_score_explains_evidence_and_gaps(self) -> None:
        strong = {
            "title": "AI Agent 产品实习生",
            "raw_text": "负责用户需求、知识库、Prompt、Agent 产品迭代和 Figma 原型。",
            "quality": {"complete_jd": True},
        }
        weak = {
            "title": "AI 数据分析师",
            "raw_text": "负责 SQL、埋点、漏斗、指标体系和数据分析。",
            "quality": {"complete_jd": True},
        }
        strong_result = classify_job(strong, CONFIG)
        weak_result = classify_job(weak, CONFIG)
        self.assertGreater(strong_result["match_score"], weak_result["match_score"])
        self.assertEqual(strong_result["match_level"], "high")
        self.assertTrue(strong_result["matched_evidence"])
        self.assertTrue(weak_result["capability_gaps"])

        jobs = [
            {**weak, "company": "B", "screening": weak_result, "novelty": "new"},
            {**strong, "company": "A", "screening": strong_result, "novelty": "new"},
        ]
        self.assertEqual(sort_jobs_by_match(jobs)[0]["company"], "A")


if __name__ == "__main__":
    unittest.main()
