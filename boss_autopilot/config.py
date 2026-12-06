from __future__ import annotations

import copy
import importlib.util
import os
from pathlib import Path
from typing import Any

from .settings import load_user_settings, settings_path, settings_to_config
from .safety import ENABLE_REAL_SEND, HARD_DAILY_SEND_LIMIT, HARD_MAX_SEND_PER_RUN, clamp_delay, clamp_limit


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"


CONFIG: dict[str, Any] = {
    "target_url": "https://www.zhipin.com/web/geek/jobs",
    "history_url": "https://www.zhipin.com/web/geek/chat",
    # ===== 多关键词轮扫（v1.3）=====
    # 扫描时会用下面每个关键词分别搜索一次，再把结果合并去重。
    # 列表留空表示不轮扫，只扫当前停留的页面。
    "search_keywords": [],
    # BOSS 城市代码：101280600 = 深圳
    "search_city_code": "101280600",
    # BOSS 经验代码：108 = 在校生，102 = 应届生（多个用逗号连接）
    "search_experience_codes": "108,102",
    # 每个关键词最多从列表页收集多少张岗位卡片
    "scan_limit_per_keyword": 15,
    # 每次扫描最多打开多少个"新岗位"的详情页读完整 JD（旧岗位不打开，节省时间）
    "scan_detail_limit": 40,
    "cdp_host": "127.0.0.1",
    "cdp_port": 9222,
    "chrome_user_data_dir": str(DATA_DIR / "chrome_profile"),
    # macOS 使用 open -g 启动专用 Chrome，运行时不抢当前应用焦点。
    "launch_in_background": True,
    "state_path": str(DATA_DIR / "state.json"),
    "logs_dir": str(DATA_DIR / "logs"),
    "dry_run": True,
    "max_jobs_per_run": 5,
    "daily_send_limit": 20,
    "scan_limit_per_run": 100,
    "send_limit_per_batch": 5,
    "require_selection_before_send": True,
    "require_send_confirmation": True,
    "resume": True,
    "send_greeting": True,
    "send_portfolio": True,
    "send_resume_image": False,
    "send_caution_jobs": False,
    # jd_tailored：根据每个岗位的完整 JD 生成；fixed：原样使用 greeting_text。
    "greeting_mode": "jd_tailored",
    "greeting_text": "您好，我对该岗位方向比较感兴趣，也具备相关项目、学习或实习经历。看到岗位要求后觉得与我的背景有一定匹配，期待进一步沟通。",
    "portfolio_url": "",
    "resume_image_path": "",
    "artifact_paths": {
        "history_snapshot": str(DATA_DIR / "history_snapshot.json"),
        "job_scan": str(DATA_DIR / "job_scan.json"),
        "raw_jobs": str(DATA_DIR / "raw_jobs.jsonl"),
        "normalized_jobs": str(DATA_DIR / "normalized_jobs.jsonl"),
        "job_decisions": str(DATA_DIR / "job_decisions.json"),
        "outreach_plan": str(DATA_DIR / "outreach_plan.json"),
        "selected_jobs": str(DATA_DIR / "selected_jobs.json"),
        "chat_history_keys": str(DATA_DIR / "chat_history_keys.json"),
        "scan_registry": str(DATA_DIR / "scan_registry.json"),
        "run_log": str(DATA_DIR / "run_log.jsonl"),
        "diagnostics": str(DATA_DIR / "diagnostics.json"),
        "manual_flow_recording": str(DATA_DIR / "manual_flow_recording.json"),
        "analysis_export": str(DATA_DIR / "analysis_jobs.jsonl"),
    },
    # 所有完整 JD 和分析结果只写入本地 SQLite/JSONL。
    "analysis_db_path": str(DATA_DIR / "boss_analysis.db"),
    "candidate_profile": {
        "name": "",
        "identity": "请在设置里填写你的身份背景",
        "target_title": "请在设置里填写目标岗位",
        "availability": "请在设置里填写你的到岗时间和可工作周期",
        "portfolio_focus": [
            "请在设置里填写你的项目经历和能力证据",
        ],
    },
    "screening": {
        "location_screening": {
            "enabled": False,
            "allowed": [],
            "excluded": [],
            "allow_remote": False,
            "unknown_as": "caution",
        },
        "allow_five_days_per_week": True,
        "reject_six_days_per_week": True,
        "require_weekends_off": True,
        "hard_skip_terms": [
            "单休",
            "单双休",
            "大小周",
            "做六休一",
            "周休1天",
            "周休一天",
            "月休4天",
            "月休四天",
            "排班制",
            "轮休",
            "调休",
            "周末轮值",
            "周末值班",
            "周末加班",
            "周末支持",
            "值班保障",
            "6天/周",
            "六天/周",
            "每周6天",
            "每周六天",
            "一周6天",
            "一周六天",
            "5-6天",
            "五到六天",
        ],
        "risk_terms": [
            "每周到岗5天",
            "每周 5 天",
            "5天/周",
            "五天/周",
        ],
        "preferred_keywords": [
            "AI产品",
            "AI 产品",
            "产品实习",
            "产品经理",
            "AI应用",
            "AI 应用",
            "Agent",
            "智能体",
            "RAG",
            "知识库",
            "Prompt",
            "AIGC",
            "内容分发",
            "推荐",
            "搜索",
            "用户反馈",
            "需求分析",
            "PRD",
            "原型",
            "AI Coding",
            "自动化",
            "产品运营",
            "用户运营",
            "内容运营",
        ],
        "skip_role_keywords": [
            "销售",
            "电销",
            "电话销售",
            "客服",
            "地推",
            "主播",
            "剪辑",
            "纯平面",
            "平面设计",
            "视觉设计",
            "UI设计",
            "UI 设计",
            "UX设计",
            "交互设计师",
            "设计实习生",
            "行政",
            "人事",
            "招聘专员",
            "后端开发",
            "Java开发",
            "C++",
            "算法工程师",
        ],
    },
    "delay_between_jobs": (6.0, 12.0),
    "delay_after_contact": (2.0, 4.0),
    "delay_after_message": (1.0, 2.0),
    "scroll_wait": 1.5,
    "page_timeout": 30.0,
    "element_timeout": 5.0,
    # 等待“立即沟通/继续沟通”按钮出现的最长时间（秒）。
    # BOSS 详情页会先经过安全检查中转跳转，按钮由 JS 延迟渲染，必须轮询等待。
    "contact_button_timeout": 12.0,
    # 点击沟通按钮后等待聊天输入框出现的最长时间（秒）。
    # 点击后会跳转到聊天页面，加载较慢，需要比通用 element_timeout 更长。
    "chat_input_timeout": 15.0,
    "selector_hints": {
        "job_cards": [
            ".job-card-wrap",
            ".job-card-box",
            "[class*='job-card']",
        ],
        "detail_scopes": [
            ".job-detail-box",
            ".job-detail-card",
            ".job-detail-container",
            ".job-detail",
            ".job-detail-content",
            ".detail-box",
            ".detail-content",
            "[class*='job-detail']",
            "[class*='detail-content']",
        ],
        "chat_inputs": [
            "textarea",
            "[contenteditable='true']",
            "[class*='input'][contenteditable='true']",
        ],
        "chat_messages": [
            "[class*='message']",
            "[class*='msg']",
            ".chat-message",
        ],
    },
    "stop_text_markers": [
        "验证码",
        "行为验证",
        "安全验证",
        "拖动滑块",
        "访问过于频繁",
    ],
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config() -> dict[str, Any]:
    config = copy.deepcopy(CONFIG)
    local_path = BASE_DIR / "local_config.py"
    if local_path.exists():
        spec = importlib.util.spec_from_file_location("boss_autopilot_local_config", local_path)
        if spec and spec.loader:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            local_config = getattr(module, "CONFIG", {})
            if not isinstance(local_config, dict):
                raise TypeError("local_config.py must define CONFIG as a dict")
            config = deep_merge(config, local_config)
    if settings_path().exists():
        config = deep_merge(config, settings_to_config(load_user_settings()))
    if os.environ.get("BOSS_AUTOPILOT_DEMO") == "1":
        demo_root = Path(os.environ.get("BOSS_AUTOPILOT_DEMO_DIR", "/tmp/boss-autopilot-demo"))
        config["dry_run"] = True
        config["state_path"] = str(demo_root / "state.json")
        config["logs_dir"] = str(demo_root / "logs")
        config["analysis_db_path"] = str(demo_root / "analysis.db")
        config["artifact_paths"] = {key: str(demo_root / "artifacts" / Path(value).name) for key, value in config["artifact_paths"].items()}
    config["dry_run"] = bool(config.get("dry_run", True)) or not ENABLE_REAL_SEND
    config["max_jobs_per_run"] = clamp_limit(config.get("max_jobs_per_run", HARD_MAX_SEND_PER_RUN), HARD_MAX_SEND_PER_RUN)
    config["send_limit_per_batch"] = clamp_limit(config.get("send_limit_per_batch", HARD_MAX_SEND_PER_RUN), HARD_MAX_SEND_PER_RUN)
    config["daily_send_limit"] = clamp_limit(config.get("daily_send_limit", HARD_DAILY_SEND_LIMIT), HARD_DAILY_SEND_LIMIT)
    if not config["dry_run"]:
        config["delay_between_jobs"] = clamp_delay(config.get("delay_between_jobs"))
    return config


def validate_materials(config: dict[str, Any], require_sendable: bool = True) -> list[str]:
    errors: list[str] = []
    if clamp_limit(config.get("max_jobs_per_run", 0), HARD_MAX_SEND_PER_RUN) <= 0:
        errors.append("max_jobs_per_run 必须大于 0。")
    if not require_sendable:
        return errors
    if not config.get("send_greeting") and not config.get("send_portfolio") and not config.get("send_resume_image"):
        errors.append("至少需要开启一个发送项：打招呼、作品集链接或简历图片。")
    if (
        config.get("send_greeting")
        and config.get("greeting_mode") == "fixed"
        and not str(config.get("greeting_text", "")).strip()
    ):
        errors.append("greeting_mode=fixed 时必须填写 greeting_text。")
    if config.get("send_portfolio") and not str(config.get("portfolio_url", "")).strip():
        errors.append("send_portfolio=True 时必须填写 portfolio_url。")
    if config.get("send_resume_image"):
        resume_path = Path(str(config.get("resume_image_path", ""))).expanduser()
        if not str(config.get("resume_image_path", "")).strip():
            errors.append("send_resume_image=True 时必须填写 resume_image_path。")
        elif not resume_path.exists():
            errors.append(f"简历图片不存在：{resume_path}")
    return errors
