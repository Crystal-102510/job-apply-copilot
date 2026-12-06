from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from boss_autopilot.config import CONFIG
from boss_autopilot.boss import guess_title as guess_boss_card_title
from boss_autopilot.boss import page_requires_login
from boss_autopilot.jd import extract_job, trim_job_text
from boss_autopilot.storage import read_jsonl, write_jsonl


class JdExtractionTest(unittest.TestCase):
    def test_trim_job_text_removes_boss_page_controls_before_jd(self) -> None:
        text = (
            "AI 产品实习生 收藏 微信扫码分享 举报 "
            "职位描述 G端产品 AI产品 【岗位职责】1、参与需求分析。"
            "【任职要求】1、本科。 工作地址 深圳南山区"
        )
        cleaned = trim_job_text(text)
        self.assertTrue(cleaned.startswith("职位描述"))
        self.assertNotIn("微信扫码分享", cleaned)
        self.assertNotIn("举报", cleaned)
        self.assertNotIn("工作地址", cleaned)

    def test_extract_ai_product_jd_fields(self) -> None:
        job = {
            "job_key": "abc",
            "title": "AI 产品实习生",
            "company": "示例科技",
            "link": "https://www.zhipin.com/job_detail/abc.html",
            "detail_text": (
                "AI 产品实习生 深圳 150-200元/天 本科及以上 经验不限 每周5天 双休 3个月以上 "
                "岗位职责：1. 负责 Agent 知识库和 Prompt 问答流程设计；2. 梳理用户反馈并输出 PRD。"
                "任职要求：1. 熟悉 AI 产品和 AIGC；2. 能使用 Figma 和 AI Coding 工具。"
            ),
        }
        normalized = extract_job(job, CONFIG)
        self.assertEqual(normalized["company"], "示例科技")
        self.assertEqual(normalized["title"], "AI 产品实习生")
        self.assertEqual(normalized["extracted"]["location"], "深圳")
        self.assertIn("150-200", normalized["extracted"]["salary"])
        self.assertEqual(normalized["extracted"]["education"], "本科及以上")
        self.assertIn("每周5天", normalized["extracted"]["intern_days"])
        self.assertEqual(normalized["extracted"]["weekend"], "双休")
        self.assertTrue(normalized["quality"]["complete_jd"])

    def test_extract_unnumbered_boss_detail(self) -> None:
        job = {
            "job_key": "boss-detail",
            "title": "AIGC 产品运营实习生",
            "company": "内容科技",
            "detail_text": (
                "职位详情：负责 AIGC 内容产品的用户反馈整理、需求分析和内容分发策略协助。"
                "跟进 Prompt 效果、知识库内容清洗和产品迭代记录。"
                "任职要求：本科及以上，深圳，每周5天，双休，能连续实习4个月以上，熟悉 AI 产品或内容运营。"
            ),
        }
        normalized = extract_job(job, CONFIG)
        self.assertTrue(normalized["quality"]["complete_jd"])
        self.assertTrue(normalized["extracted"]["responsibilities"])
        self.assertTrue(normalized["extracted"]["requirements"])
        self.assertEqual(normalized["extracted"]["weekend"], "双休")

    def test_requirements_fallback_to_full_jd_when_section_missing(self) -> None:
        raw_jd = (
            "职位详情：AI 产品实习生 深圳 150-200元/天 本科 每周5天 双休。"
            "参与 Agent 产品的需求调研、Prompt 测试、用户反馈整理和 PRD 文档协助，"
            "需要对 AIGC 工具有兴趣，能跟进问题并整理清晰的产品记录。"
        )
        normalized = extract_job(
            {
                "job_key": "fallback-full-jd",
                "title": "AI 产品实习生",
                "company": "示例科技",
                "detail_text": raw_jd,
            },
            CONFIG,
        )
        self.assertEqual(normalized["extracted"]["requirements"], [raw_jd])
        self.assertTrue(normalized["quality"]["requirements_fallback_to_full_jd"])

    def test_extract_card_fields_and_boss_digits(self) -> None:
        job = {
            "job_key": "boss-card",
            "title": "AI+金融服务产品实习生",
            "company": "示例智投",
            "card_text": "AI+金融服务产品实习生 \ue032\ue036\ue031-\ue033\ue031\ue031元/天 5天/周 6个月 本科 示例智投 深圳",
            "detail_text": (
                "职位描述 岗位职责 1. 负责 AI 产品需求分析和 PRD 撰写。"
                "职位要求 本科生或研究生，关注 AI 产品。"
            ),
        }
        normalized = extract_job(job, CONFIG)
        self.assertEqual(normalized["extracted"]["salary"], "150-200元/天")
        self.assertEqual(normalized["extracted"]["intern_days"], "5天/周")
        self.assertEqual(normalized["extracted"]["intern_duration"], "6个月")
        self.assertEqual(normalized["extracted"]["education"], "本科及以上")
        self.assertEqual(normalized["extracted"]["location"], "深圳")

    def test_boss_card_title_does_not_stop_at_private_font(self) -> None:
        self.assertEqual(
            guess_boss_card_title("产\ue000品实习生 5天/周 6个月 硕士 深圳辰普森 深圳"),
            "产品实习生",
        )

    def test_login_required_detection_ignores_share_qr_text(self) -> None:
        self.assertFalse(page_requires_login("微信扫码分享 举报 职位描述 AI 产品实习生"))
        self.assertTrue(page_requires_login("岗位职责 1. 参与需求分析 登录查看完整内容"))
        self.assertTrue(page_requires_login("", "https://login.zhipin.com/"))

    def test_weak_one_char_title_is_recovered_from_card_text(self) -> None:
        normalized = extract_job(
            {
                "job_key": "weak-title",
                "title": "产",
                "company": "示例创新科技",
                "card_text": "产品实习 4天/周 3个月 本科 示例创新科技 深圳",
                "detail_text": "",
            },
            CONFIG,
        )
        self.assertEqual(normalized["title"], "产品实习")

    def test_jsonl_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "rows.jsonl"
            write_jsonl(path, [{"a": 1}, {"b": "中文"}])
            self.assertEqual(read_jsonl(path), [{"a": 1}, {"b": "中文"}])


if __name__ == "__main__":
    unittest.main()
