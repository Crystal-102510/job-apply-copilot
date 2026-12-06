from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from boss_autopilot import config as config_module
from boss_autopilot.safety import (
    ENABLE_REAL_SEND,
    HARD_DAILY_SEND_LIMIT,
    HARD_MAX_SEND_PER_RUN,
    clamp_delay,
    clamp_limit,
)


class SafetyTests(unittest.TestCase):
    def test_disabled_switch_forces_live_settings_and_local_config_to_dry_run(self) -> None:
        self.assertFalse(ENABLE_REAL_SEND)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "local_config.py").write_text("CONFIG = {'dry_run': False}\n", encoding="utf-8")
            settings_file = root / "settings.json"
            settings_file.write_text(json.dumps({"send_mode": "live"}), encoding="utf-8")
            with patch.object(config_module, "BASE_DIR", root), patch.object(config_module, "settings_path", return_value=settings_file):
                self.assertTrue(config_module.load_config()["dry_run"])

    def test_hard_limits_clamp_to_constants(self) -> None:
        self.assertEqual(clamp_limit(1000, HARD_MAX_SEND_PER_RUN), 5)
        self.assertEqual(clamp_limit(1000, HARD_DAILY_SEND_LIMIT), 20)
        self.assertEqual(clamp_limit(2, HARD_MAX_SEND_PER_RUN), 2)

    def test_live_delay_is_clamped_up(self) -> None:
        self.assertEqual(clamp_delay((1, 2)), (30.0, 90.0))
        self.assertEqual(clamp_delay((60, 120)), (60.0, 120.0))

    def test_demo_scan_does_not_connect_to_zhipin(self) -> None:
        from boss_autopilot import web_console

        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
            "BOSS_AUTOPILOT_DEMO": "1",
            "BOSS_AUTOPILOT_DEMO_DIR": temp,
        }), patch.object(web_console, "connect_to_zhipin") as connect:
            result = web_console.scan_jobs()
        connect.assert_not_called()
        self.assertGreaterEqual(result["count"], 6)
        self.assertTrue(all(str(job["url"]).startswith("https://example.invalid/") for job in result["jobs"]))


if __name__ == "__main__":
    unittest.main()
