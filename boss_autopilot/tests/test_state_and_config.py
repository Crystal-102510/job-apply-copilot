from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from boss_autopilot.config import CONFIG, deep_merge, validate_materials
from boss_autopilot.browser import background_chrome_command, chrome_paths_windows
from boss_autopilot.friendly_errors import explain_error
from boss_autopilot.settings import load_user_settings, save_user_settings, settings_to_config
from boss_autopilot.state import StateStore


class StateStoreTest(unittest.TestCase):
    def test_record_sent_and_reload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            store = StateStore(path)
            store.record("abc", "sent", {"role": "AI 产品"})

            reloaded = StateStore(path)
            self.assertTrue(reloaded.has("abc"))
            self.assertEqual(reloaded.total_sent(), 1)

    def test_failed_does_not_count_as_sent(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            store = StateStore(path)
            store.record("abc", "failed", {"error": "x"})
            self.assertFalse(store.has("abc"))
            self.assertEqual(store.total_sent(), 0)

    def test_verified_sent_counts_as_sent(self) -> None:
        # v1.5：verified_sent（核实聊天里材料齐全）和 sent 一样计入已投递账本
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            store = StateStore(path)
            store.record("job-a", "verified_sent", {"skipped_parts": ["greeting", "portfolio"]})
            self.assertTrue(store.has("job-a"))

    def test_sent_parts_union_across_records(self) -> None:
        # v1.5：汇总历史上所有记录里"确认发出去"的材料项，中途失败的也算
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            store = StateStore(path)

            # 第一次投递：打招呼发出去了，作品集失败
            store.record("job-a", "failed", {"error": "作品集链接发送失败", "sent_parts": ["greeting"]})
            self.assertEqual(store.sent_parts("job-a"), {"greeting"})

            # 第二次补投：作品集发出去了
            store.record("job-a", "sent", {"sent_parts": ["portfolio"]})
            self.assertEqual(store.sent_parts("job-a"), {"greeting", "portfolio"})

            # 没有记录的岗位返回空集合
            self.assertEqual(store.sent_parts("job-b"), set())

    def test_daily_quota_counts_only_sent_records(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            store = StateStore(path)
            for index in range(3):
                store.record(f"job-{index}", "sent", {})
            store.record("failed-job", "failed", {})
            self.assertEqual(store.sent_today(), 3)
            self.assertEqual(store.remaining_today(50), 47)


class ConfigTest(unittest.TestCase):
    def test_background_chrome_command_does_not_activate_app(self) -> None:
        config = {
            "chrome_user_data_dir": "/tmp/boss-profile",
            "cdp_port": 9222,
            "target_url": "https://www.zhipin.com/web/geek/jobs",
        }
        command = background_chrome_command(
            config,
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        )
        self.assertEqual(command[:6], ["/usr/bin/open", "-g", "-n", "-a", "Google Chrome", "--args"])
        self.assertIn("--remote-debugging-port=9222", command)
        self.assertIn("--user-data-dir=/tmp/boss-profile", command)

    def test_windows_chrome_command_uses_direct_executable(self) -> None:
        config = {
            "chrome_user_data_dir": r"C:\Users\demo\.boss-autopilot\chrome_profile",
            "cdp_port": 9222,
            "target_url": "https://www.zhipin.com/web/geek/jobs",
        }
        command = background_chrome_command(
            config,
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            platform_name="win32",
        )
        self.assertEqual(command[0], r"C:\Program Files\Google\Chrome\Application\chrome.exe")
        self.assertIn("--remote-debugging-port=9222", command)
        self.assertTrue(any(item.startswith("--user-data-dir=") for item in command))
        self.assertNotIn("/usr/bin/open", command)

    def test_windows_chrome_candidates_include_program_files(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "PROGRAMFILES": r"C:\Program Files",
                "PROGRAMFILES(X86)": r"C:\Program Files (x86)",
                "LOCALAPPDATA": r"C:\Users\demo\AppData\Local",
            },
        ):
            candidates = chrome_paths_windows()
        self.assertIn(r"C:\Program Files/Google/Chrome/Application/chrome.exe", candidates)
        self.assertIn(r"C:\Program Files (x86)/Google/Chrome/Application/chrome.exe", candidates)

    def test_deep_merge_nested_dict(self) -> None:
        merged = deep_merge({"a": {"b": 1, "c": 2}}, {"a": {"b": 3}})
        self.assertEqual(merged, {"a": {"b": 3, "c": 2}})

    def test_validate_requires_portfolio_when_enabled(self) -> None:
        config = dict(CONFIG)
        config["send_portfolio"] = True
        config["portfolio_url"] = ""
        errors = validate_materials(config)
        self.assertTrue(any("portfolio_url" in error for error in errors))

    def test_jd_tailored_greeting_does_not_require_fixed_text(self) -> None:
        config = dict(CONFIG)
        config["greeting_mode"] = "jd_tailored"
        config["greeting_text"] = ""
        config["send_portfolio"] = False
        self.assertEqual(validate_materials(config), [])

    def test_validate_requires_resume_path_when_enabled(self) -> None:
        config = dict(CONFIG)
        config["send_portfolio"] = False
        config["send_resume_image"] = True
        config["resume_image_path"] = "/not/exist/resume.png"
        errors = validate_materials(config)
        self.assertTrue(any("简历图片不存在" in error for error in errors))

    def test_user_settings_drive_live_mode_and_target_keywords(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict("os.environ", {"BOSS_AUTOPILOT_USER_DIR": temp_dir}):
                saved = save_user_settings(
                    {
                        "send_mode": "live",
                        "profile": {"identity": "测试候选人"},
                        "materials": {
                            "send_greeting": True,
                            "send_portfolio": False,
                            "send_resume_image": False,
                            "portfolio_url": "",
                            "resume_image_path": "",
                        },
                        "active_target_id": "pm",
                        "targets": [
                            {
                                "id": "pm",
                                "name": "产品实习",
                                "search_keywords": ["AI 产品", "Agent"],
                                "preferred_keywords": ["AI产品"],
                                "skip_keywords": ["销售"],
                                "greeting_templates": ["您好，我是{identity}，想沟通{job_title}。"],
                            }
                        ],
                    }
                )
                loaded = load_user_settings()
                self.assertEqual(loaded["send_mode"], "live")
                config = settings_to_config(saved)
                self.assertTrue(config["dry_run"])
                self.assertEqual(config["search_keywords"], ["AI 产品", "Agent"])
                self.assertEqual(config["screening"]["skip_role_keywords"], ["销售"])

    def test_friendly_errors_explain_timeout_and_memory(self) -> None:
        timeout = explain_error("Runtime.evaluate timed out")
        self.assertIn("超时", timeout["title"])
        self.assertTrue(any("网络" in item or "刷新" in item for item in timeout["suggestions"]))

        memory = explain_error("MemoryError: cannot allocate memory")
        self.assertIn("内存", memory["title"])
        self.assertTrue(any("关闭" in item for item in memory["suggestions"]))


if __name__ == "__main__":
    unittest.main()
