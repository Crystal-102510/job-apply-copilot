from __future__ import annotations

from typing import Any


PORTFOLIO_MESSAGE_PREFIX = "您好，我的作品集中有更完整的项目思路、产品分析和落地过程，烦请查阅："
OUTREACH_STEP_ORDER = ("greeting", "portfolio", "resume_image")


def portfolio_message(config: dict[str, Any]) -> str:
    """Build the fixed portfolio sentence from the configured URL."""
    url = str(config.get("portfolio_url") or "").strip()
    return f"{PORTFOLIO_MESSAGE_PREFIX}{url}" if url else ""


def text_materials(greeting: str, config: dict[str, Any]) -> list[tuple[str, str]]:
    """Return enabled text materials in the fixed delivery order."""
    materials: list[tuple[str, str]] = []
    if config.get("send_greeting") and str(greeting).strip():
        materials.append(("greeting", str(greeting).strip()))
    portfolio = portfolio_message(config)
    if config.get("send_portfolio") and portfolio:
        materials.append(("portfolio", portfolio))
    return materials


def enabled_step_names(config: dict[str, Any]) -> list[str]:
    enabled = {
        "greeting": bool(config.get("send_greeting")),
        "portfolio": bool(config.get("send_portfolio")),
        "resume_image": bool(config.get("send_resume_image")),
    }
    return [step for step in OUTREACH_STEP_ORDER if enabled[step]]
