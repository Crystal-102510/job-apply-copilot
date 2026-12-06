from __future__ import annotations

import re
from typing import Any

from .rules import combined_text, normalize_text


SECTION_HEADINGS = [
    "职位详情",
    "岗位职责",
    "工作职责",
    "工作内容",
    "职位描述",
    "岗位描述",
    "工作描述",
    "任职要求",
    "岗位要求",
    "职位要求",
    "我们希望你",
    "你需要",
    "加分项",
    "优先",
    "Bonus",
    "加分",
]


def extract_job(job: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    source_text = normalize_text(str(job.get("detail_text") or job.get("raw_text") or combined_text(job)))
    raw_text = trim_job_text(source_text)
    card_text = normalize_text(str(job.get("card_text", "")))
    # 地点、薪资等元数据可能位于 JD 正文之前，字段识别使用原始文本；
    # 网页展示和职责提取使用已清理的 raw_text。
    field_text = normalize_text(" ".join([card_text, source_text]))
    title = normalize_text(str(job.get("title", "")))
    if is_weak_title(title):
        title = guess_title(card_text) or guess_title(raw_text)
    company = normalize_text(str(job.get("company", ""))) or guess_company(raw_text)
    responsibilities = extract_section_items(
        raw_text,
        ["职位详情", "岗位职责", "工作职责", "工作内容", "职位描述", "岗位描述", "工作描述", "你将负责"],
    )
    requirements = extract_section_items(raw_text, ["任职要求", "岗位要求", "职位要求", "我们希望你", "你需要"])
    requirements, requirements_fallback_to_full_jd = fallback_requirements_to_full_jd(requirements, raw_text)
    extracted = {
        "location": extract_location(card_text) or extract_location(source_text),
        "salary": extract_salary(card_text) or normalize_text(str(job.get("salary", ""))) or extract_salary(source_text),
        "education": extract_education(field_text),
        "experience": extract_experience(field_text),
        "intern_days": extract_intern_days(field_text),
        "weekend": extract_weekend(source_text),
        "intern_duration": extract_intern_duration(field_text),
        "responsibilities": responsibilities,
        "requirements": requirements,
        "bonus": extract_section_items(raw_text, ["加分项", "优先考虑", "优先", "Bonus", "加分"]),
    }
    quality = assess_quality(raw_text, extracted)
    quality["requirements_fallback_to_full_jd"] = requirements_fallback_to_full_jd
    return {
        "job_id": job.get("job_key") or stable_text_key(company + title + raw_text[:120]),
        "source": job.get("source", "current_search"),
        "company": company,
        "title": title,
        "url": job.get("link") or job.get("page_url") or "",
        # Card text can contain recruiter names or contact snippets; persist only parsed job fields.
        "card_text": "",
        "raw_text": raw_text,
        "extracted": extracted,
        "quality": quality,
    }


def fallback_requirements_to_full_jd(requirements: list[str] | None, raw_text: str) -> tuple[list[str], bool]:
    requirements = list(requirements or [])
    if requirements or not raw_text:
        return requirements, False
    return [raw_text], True


def assess_quality(raw_text: str, extracted: dict[str, Any]) -> dict[str, Any]:
    missing = []
    if len(raw_text) < 90:
        missing.append("raw_text_too_short")
    for key in ["location", "salary", "education", "intern_days", "weekend"]:
        if not extracted.get(key):
            missing.append(key)
    has_jd_marker = any(heading in raw_text for heading in SECTION_HEADINGS)
    has_structured_sections = bool(extracted.get("requirements") or extracted.get("responsibilities"))
    return {
        "raw_text_length": len(raw_text),
        "complete_jd": len(raw_text) >= 90 and (has_structured_sections or has_jd_marker),
        "missing": missing,
    }


def trim_job_text(text: str) -> str:
    if not text:
        return ""
    start_markers = ["职位描述", "岗位职责", "工作职责", "工作内容", "职位详情"]
    starts = [text.find(marker) for marker in start_markers if text.find(marker) >= 0]
    if starts:
        # 职位标题之前常混入“微信扫码分享 / 举报 / 收藏”等
        # BOSS 页面控件文字。从第一个 JD 正文标题开始保留即可。
        text = text[min(starts) :]
    else:
        # 极少数 JD 没有标准标题，仅移除明确的页面操作文案。
        text = re.sub(r"^(?:收藏\s*)?(?:微信扫码分享\s*)?(?:举报\s*)?", "", text).strip()
    stop_markers = [
        "竞争力分析",
        "BOSS 安全提示",
        "BOSS安全提示",
        "公司介绍",
        "公司简介",
        "工商信息",
        "工作地址",
        "更多职位",
        "看过该职位的人还看了",
        "精选职位",
    ]
    stops = [text.find(marker) for marker in stop_markers if text.find(marker) > 20]
    if stops:
        text = text[: min(stops)]
    # JD exports may append recruiter contact details; strip those before any local persistence.
    text = re.sub(r"(?:联系人|招聘者|招聘人|HR联系方式|联系方式|联系电话|手机号码|手机号|微信号|微信)\s*[:：]?\s*[^。；;]*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b1[3-9]\d{9}\b|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", "", text, flags=re.IGNORECASE)
    return normalize_text(text)


def extract_location(text: str) -> str:
    match = re.search(r"(深圳|广州|北京|上海|杭州|成都|武汉|南京|苏州|远程|线上)(?:[·\-][\u4e00-\u9fffA-Za-z0-9]{1,12})?", text)
    return match.group(0).strip()[:30] if match else ""


def extract_salary(text: str) -> str:
    patterns = [
        r"\d+\s*[-~—]\s*\d+\s*[kK]",
        r"\d+\s*[-~—]\s*\d+\s*元/天",
        r"\d+\s*[-~—]\s*\d+\s*/天",
        r"\d+\s*元/天",
        r"\d+\s*[kK]",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(0)
    return ""


def extract_education(text: str) -> str:
    if "本科" in text and ("研究生" in text or "硕士" in text):
        return "本科及以上"
    if "硕士及以上" in text or "研究生及以上" in text:
        return "硕士及以上"
    if "硕士" in text or "研究生" in text:
        return "硕士/研究生"
    if "本科及以上" in text:
        return "本科及以上"
    if "本科" in text:
        return "本科"
    if "大专" in text:
        return "大专"
    return ""


def extract_experience(text: str) -> str:
    patterns = [
        r"经验不限",
        r"在校/应届",
        r"应届",
        r"\d+\s*[-~—]\s*\d+\s*年",
        r"\d+\s*年(以上)?",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(0)
    return ""


def extract_intern_days(text: str) -> str:
    patterns = [
        r"每周\s*[1-7一二三四五六七]\s*天",
        r"[1-7一二三四五六七]\s*天/周",
        r"一周\s*[1-7一二三四五六七]\s*天",
        r"到岗\s*[1-7一二三四五六七]\s*天",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(0)
    return ""


def extract_weekend(text: str) -> str:
    if any(term in text for term in ["单双休", "大小周"]):
        return "单双休/大小周"
    if "单休" in text:
        return "单休"
    if "双休" in text:
        return "双休"
    if any(term in text for term in ["轮休", "排班"]):
        return "轮休/排班"
    return ""


def extract_intern_duration(text: str) -> str:
    patterns = [
        r"\d+\s*个月(以上|起)?",
        r"[一二三四五六七八九十]\s*个月(以上|起)?",
        r"长期实习",
        r"可长期",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(0)
    return ""


def extract_section_items(text: str, headings: list[str]) -> list[str]:
    for heading in headings:
        index = text.find(heading)
        if index >= 0:
            fragment = text[index + len(heading) : index + 900]
            next_indexes = [
                fragment.find(other)
                for other in SECTION_HEADINGS
                if other != heading and fragment.find(other) > 20
            ]
            if next_indexes:
                fragment = fragment[: min(next_indexes)]
            return split_items(fragment)
    return []


def split_items(fragment: str) -> list[str]:
    parts = re.split(r"(?:\d+[.、)]|[•·\-]|；|;)", fragment)
    cleaned = []
    candidates = parts[1:] if len(parts) > 1 else re.split(r"[。；;]", fragment)
    for part in candidates:
        value = normalize_text(part)
        value = re.sub(
            r"^(职位详情|岗位职责|工作职责|工作内容|职位描述|岗位描述|工作描述|任职要求|岗位要求|职位要求|加分项|优先考虑|优先|Bonus|加分)[:：]?",
            "",
            value,
        ).strip()
        if len(value) > 200:
            value = value[:200].rstrip()
        if 8 <= len(value):
            cleaned.append(value)
        if len(cleaned) >= 6:
            break
    return cleaned


def guess_title(text: str) -> str:
    text = normalize_text(text)
    field_marker = re.search(
        r"\s(?:\d+\s*天/周|每周\s*\d+\s*天|\d+\s*个月|本科|大专|硕士|博士|学历不限|经验不限|在校/应届)",
        text,
    )
    if field_marker and field_marker.start() > 1:
        candidate = text[: field_marker.start()].strip()
        if any(term in candidate for term in ["产品", "AI", "AIGC", "Agent", "运营", "设计", "实习", "经理"]):
            return candidate[:60]
    for pattern in [r"([A-Za-z0-9+/ ]*AI[A-Za-z0-9+/ ]*产品[\u4e00-\u9fffA-Za-z0-9/ ]{0,20})", r"([\u4e00-\u9fffA-Za-z0-9/ ]{0,20}产品[\u4e00-\u9fffA-Za-z0-9/ ]{0,20})"]:
        match = re.search(pattern, text)
        if match:
            return normalize_text(match.group(1))[:60]
    return ""


def is_weak_title(title: str) -> bool:
    title = normalize_text(title)
    return len(title) <= 1 or title in {"产", "产品", "岗", "职位"}


def guess_company(text: str) -> str:
    match = re.search(r"([\u4e00-\u9fffA-Za-z0-9]{2,24}(?:科技|智能|网络|信息|文化|传媒|公司|集团))", text)
    return match.group(1) if match else ""


def stable_text_key(text: str) -> str:
    import hashlib

    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]
