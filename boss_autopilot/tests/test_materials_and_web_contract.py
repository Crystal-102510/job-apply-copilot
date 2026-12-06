from __future__ import annotations

import unittest
from pathlib import Path

from boss_autopilot.materials import enabled_step_names, portfolio_message
from boss_autopilot.web_console import (
    STATE,
    approve_selected_greetings,
    generate_selected_greetings,
    selected_items,
    update_selected_greetings,
)


class MaterialsAndWebContractTest(unittest.TestCase):
    def test_portfolio_sentence_and_delivery_order_are_fixed(self) -> None:
        config = {
            "send_greeting": True,
            "send_portfolio": True,
            "send_resume_image": False,
            "portfolio_url": "https://my.feishu.cn/wiki/example",
        }
        self.assertEqual(enabled_step_names(config), ["greeting", "portfolio"])
        self.assertEqual(
            portfolio_message(config),
            "您好，我的作品集中有更完整的项目思路、产品分析和落地过程，烦请查阅：https://my.feishu.cn/wiki/example",
        )

    def test_web_console_uses_complete_jd_contract(self) -> None:
        html = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="scan">获取完整 JD</button>', html)
        self.assertIn('id="sendMode"', html)
        self.assertIn('id="saveSettings"', html)
        self.assertIn("/api/settings", html)
        self.assertIn("location.replace('http://127.0.0.1:8765/')", html)
        self.assertIn("function fullJd(job){if(job.raw_text)return job.raw_text", html)
        self.assertIn("function formatJd(text)", html)
        self.assertIn('class="jd-body"', html)
        self.assertIn("工作地址|职位发布者|竞争力分析", html)
        self.assertIn("查看完整 JD", html)
        self.assertIn("scrollIntoView({behavior:'smooth',block:'start'})", html)
        self.assertNotIn("function requirements(job)", html)

    def test_selected_job_requires_generation_and_approval(self) -> None:
        job = {
            "job_id": "job-1",
            "title": "Agent 产品实习生",
            "raw_text": "负责 Agent 知识库、Prompt 流程和用户反馈迭代。",
            "screening": {"decision": "apply"},
            "contact_status": "new",
        }
        with STATE.lock:
            STATE.jobs = [job]
            STATE.selected = []
        selected = selected_items(["job-1"])
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["greeting"], "")
        self.assertFalse(STATE.greetings_generated)
        self.assertFalse(STATE.greetings_approved)

        generated = generate_selected_greetings()
        self.assertIn("能力证据", generated[0]["greeting"])
        self.assertTrue(STATE.greetings_generated)
        self.assertFalse(STATE.greetings_approved)

        update_selected_greetings([{"job_id": "job-1", "greeting": generated[0]["greeting"] + " 谢谢。"}])
        approved = approve_selected_greetings()
        self.assertTrue(STATE.greetings_approved)
        self.assertTrue(approved[0]["greeting"].endswith("谢谢。"))

        # 改变勾选后必须重新生成和确认，旧话术不能直接投递。
        selected_items(["job-1"])
        self.assertFalse(STATE.greetings_generated)
        self.assertFalse(STATE.greetings_approved)


if __name__ == "__main__":
    unittest.main()
