from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from boss_autopilot.boss import BossAutopilot
from boss_autopilot.materials import PORTFOLIO_MESSAGE_PREFIX
from boss_autopilot.state import StateStore


class ChatRecoveryTest(unittest.TestCase):
    def make_bot(self) -> BossAutopilot:
        bot = BossAutopilot.__new__(BossAutopilot)
        bot.config = {
            "dry_run": False,
            "send_greeting": True,
            "send_portfolio": True,
            "send_resume_image": False,
            "portfolio_url": "https://portfolio.example/work",
        }
        return bot

    @patch("boss_autopilot.boss.ENABLE_REAL_SEND", True)
    def test_recovers_input_before_each_text_material(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            bot = self.make_bot()
            bot.state = StateStore(Path(temp_dir) / "state.json")
            recovery_calls: list[int] = []
            sent_texts: list[str] = []

            def recover() -> bool:
                recovery_calls.append(1)
                return True

            def send_text(text: str) -> bool:
                sent_texts.append(text)
                return True

            bot._message_text_count = lambda _text: 0
            bot._chat_input_visible = lambda: True
            bot.send_text = send_text
            sent_parts: list[str] = []
            skipped_parts: list[str] = []

            bot.send_missing_materials(
                "job-1",
                "hello",
                sent_parts,
                skipped_parts,
                ensure_input=recover,
            )

            self.assertEqual(recovery_calls, [1, 1])
            self.assertEqual(
                sent_texts,
                ["hello", f"{PORTFOLIO_MESSAGE_PREFIX}https://portfolio.example/work"],
            )
            self.assertEqual(sent_parts, ["greeting", "portfolio"])
            self.assertEqual(skipped_parts, [])

    @patch("boss_autopilot.boss.ENABLE_REAL_SEND", True)
    def test_partial_retry_only_sends_missing_portfolio(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            bot = self.make_bot()
            bot.state = StateStore(Path(temp_dir) / "state.json")
            bot.state.record("job-1", "failed", {"sent_parts": ["greeting"]})
            recovery_calls: list[int] = []
            sent_texts: list[str] = []
            bot._message_text_count = lambda _text: 0
            bot._chat_input_visible = lambda: True
            bot.send_text = lambda text: sent_texts.append(text) or True

            sent_parts: list[str] = []
            skipped_parts: list[str] = []
            bot.send_missing_materials(
                "job-1",
                "hello",
                sent_parts,
                skipped_parts,
                ensure_input=lambda: recovery_calls.append(1) or True,
            )

            self.assertEqual(recovery_calls, [1])
            self.assertEqual(sent_texts, [f"{PORTFOLIO_MESSAGE_PREFIX}https://portfolio.example/work"])
            self.assertEqual(sent_parts, ["portfolio"])
            self.assertEqual(skipped_parts, ["greeting"])

    def test_recover_does_not_accept_unmatched_open_chat(self) -> None:
        bot = self.make_bot()
        bot.config["history_url"] = "https://www.zhipin.com/web/geek/chat"
        checks = iter([False])
        bot._chat_input_matches = lambda _item: next(checks)
        navigated: list[str] = []
        bot.navigate = navigated.append
        bot._select_chat_history_item = lambda item, timeout: item["company"] == "Target Co"

        ok = bot.recover_chat_input({"company": "Target Co", "title": "PM"})

        self.assertTrue(ok)
        self.assertEqual(navigated, ["https://www.zhipin.com/web/geek/chat"])


if __name__ == "__main__":
    unittest.main()
