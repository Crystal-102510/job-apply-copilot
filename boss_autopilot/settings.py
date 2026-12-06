from __future__ import annotations

import copy
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any


DEFAULT_TARGET_ID = "ai_product"


DEFAULT_SETTINGS: dict[str, Any] = {
    "send_mode": "dry_run",
    "profile": {
        "identity": "",
        "availability": "",
        "evidence": "",
    },
    "materials": {
        "send_greeting": True,
        "send_portfolio": True,
        "send_resume_image": False,
        "portfolio_url": "",
        "resume_image_path": "",
    },
    "active_target_id": DEFAULT_TARGET_ID,
    "targets": [
        {
            "id": DEFAULT_TARGET_ID,
            "name": "AI 产品实习",
            "search_keywords": ["AI 产品实习", "Agent 产品", "智能体产品", "AIGC 产品"],
            "preferred_keywords": ["AI产品", "AI 产品", "Agent", "智能体", "知识库", "Prompt", "需求分析", "PRD"],
            "skip_keywords": ["销售", "电销", "客服", "地推", "纯平面", "平面设计", "后端开发", "Java开发"],
            "location": {
                "enabled": False,
                "allowed": [],
                "excluded": [],
                "allow_remote": False,
            },
            "greeting_templates": [
                "您好，我是{identity}。看到{job_title}和我的{matched_evidence}比较相关，想进一步沟通。",
                "您好，我关注{target_name}方向，过往有{matched_evidence}经验，看到岗位要求后觉得比较匹配，期待沟通。",
            ],
        }
    ],
}


def user_data_dir() -> Path:
    override = os.environ.get("BOSS_AUTOPILOT_USER_DIR", "").strip()
    return Path(override).expanduser() if override else Path.home() / ".boss-autopilot"


def settings_path() -> Path:
    return user_data_dir() / "settings.json"


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _list_of_strings(values: Any) -> list[str]:
    if isinstance(values, str):
        raw_values = values.replace("，", "\n").replace(",", "\n").splitlines()
    elif isinstance(values, list):
        raw_values = values
    else:
        raw_values = []
    out: list[str] = []
    for value in raw_values:
        text = str(value).strip()
        if text and text not in out:
            out.append(text)
    return out


def _normalize_target(target: dict[str, Any], fallback_index: int = 1) -> dict[str, Any]:
    target_id = str(target.get("id") or "").strip() or f"target_{fallback_index}"
    name = str(target.get("name") or "").strip() or "未命名目标"
    location = target.get("location") if isinstance(target.get("location"), dict) else {}
    return {
        "id": target_id,
        "name": name,
        "search_keywords": _list_of_strings(target.get("search_keywords")),
        "preferred_keywords": _list_of_strings(target.get("preferred_keywords")),
        "skip_keywords": _list_of_strings(target.get("skip_keywords")),
        "location": {
            "enabled": bool(location.get("enabled", False)),
            "allowed": _list_of_strings(location.get("allowed")),
            "excluded": _list_of_strings(location.get("excluded")),
            "allow_remote": bool(location.get("allow_remote", False)),
        },
        "greeting_templates": _list_of_strings(target.get("greeting_templates")),
    }


def normalize_settings(settings: dict[str, Any]) -> dict[str, Any]:
    merged = deep_merge(DEFAULT_SETTINGS, settings if isinstance(settings, dict) else {})
    send_mode = str(merged.get("send_mode") or "dry_run").strip()
    if send_mode not in {"dry_run", "live"}:
        send_mode = "dry_run"
    profile = merged.get("profile") if isinstance(merged.get("profile"), dict) else {}
    materials = merged.get("materials") if isinstance(merged.get("materials"), dict) else {}
    targets = [
        _normalize_target(target, index)
        for index, target in enumerate(merged.get("targets") or [], 1)
        if isinstance(target, dict)
    ]
    if not targets:
        targets = copy.deepcopy(DEFAULT_SETTINGS["targets"])
    active_target_id = str(merged.get("active_target_id") or "").strip()
    if active_target_id not in {target["id"] for target in targets}:
        active_target_id = targets[0]["id"]
    return {
        "send_mode": send_mode,
        "profile": {
            "identity": str(profile.get("identity") or "").strip(),
            "availability": str(profile.get("availability") or "").strip(),
            "evidence": str(profile.get("evidence") or "").strip(),
        },
        "materials": {
            "send_greeting": bool(materials.get("send_greeting", True)),
            "send_portfolio": bool(materials.get("send_portfolio", True)),
            "send_resume_image": bool(materials.get("send_resume_image", False)),
            "portfolio_url": str(materials.get("portfolio_url") or "").strip(),
            "resume_image_path": str(materials.get("resume_image_path") or "").strip(),
        },
        "active_target_id": active_target_id,
        "targets": targets,
        "updated_at": str(merged.get("updated_at") or ""),
    }


def load_user_settings() -> dict[str, Any]:
    path = settings_path()
    if not path.exists():
        return normalize_settings({})
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return normalize_settings({})
    return normalize_settings(payload)


def save_user_settings(settings: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_settings(settings)
    normalized["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    return normalized


def active_target(settings: dict[str, Any]) -> dict[str, Any]:
    target_id = str(settings.get("active_target_id") or "")
    for target in settings.get("targets") or []:
        if str(target.get("id") or "") == target_id:
            return target
    targets = settings.get("targets") or []
    return targets[0] if targets else copy.deepcopy(DEFAULT_SETTINGS["targets"][0])


def settings_to_config(settings: dict[str, Any]) -> dict[str, Any]:
    from .safety import ENABLE_REAL_SEND
    settings = normalize_settings(settings)
    target = active_target(settings)
    profile = settings["profile"]
    materials = settings["materials"]
    config: dict[str, Any] = {
        "dry_run": settings["send_mode"] != "live" or not ENABLE_REAL_SEND,
        "send_greeting": materials["send_greeting"],
        "send_portfolio": materials["send_portfolio"],
        "send_resume_image": materials["send_resume_image"],
        "portfolio_url": materials["portfolio_url"],
        "resume_image_path": materials["resume_image_path"],
        "search_keywords": target.get("search_keywords", []),
        "active_target": target,
        "candidate_profile": {
            "identity": profile["identity"],
            "availability": profile["availability"],
            "portfolio_focus": _list_of_strings(profile["evidence"]),
        "evidence": str(profile.get("evidence") or "").strip(),
        },
        "greeting_templates": target.get("greeting_templates", []),
    }
    screening: dict[str, Any] = {}
    if target.get("preferred_keywords"):
        screening["preferred_keywords"] = target["preferred_keywords"]
    if target.get("skip_keywords"):
        screening["skip_role_keywords"] = target["skip_keywords"]
    if isinstance(target.get("location"), dict):
        screening["location_screening"] = target["location"]
    if screening:
        config["screening"] = screening
    return config


def public_settings_payload() -> dict[str, Any]:
    from .safety import ENABLE_REAL_SEND
    settings = load_user_settings()
    return {
        "settings": settings,
        "settings_path": str(settings_path()),
        "user_data_dir": str(user_data_dir()),
        "real_send_enabled": ENABLE_REAL_SEND,
    }
