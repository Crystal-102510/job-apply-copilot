from __future__ import annotations

import re
from collections import Counter
from typing import Any


BOSS_DIGIT_TRANSLATION = str.maketrans(
    {
        "\ue031": "0",
        "\ue032": "1",
        "\ue033": "2",
        "\ue034": "3",
        "\ue035": "4",
        "\ue036": "5",
        "\ue037": "6",
        "\ue038": "7",
        "\ue039": "8",
        "\ue03a": "9",
    }
)


# 用已确认的经历去解释 JD 匹配度。评分只代表“简历/项目证据覆盖度”，
# 不表示获得面试的概率。
MATCH_CAPABILITIES: list[dict[str, Any]] = [
    {
        "name": "AI 产品与需求分析",
        "terms": ["AI产品", "AI 产品", "需求分析", "需求梳理", "PRD", "产品设计", "MVP"],
        "evidence": "（示例）需求拆解或产品文档经验，请在设置里的“能力证据”改成你自己的",
        "weight": 18,
        "confirmed": True,
    },
    {
        "name": "Agent / RAG / 知识库",
        "terms": ["Agent", "智能体", "RAG", "知识库", "Prompt", "问答"],
        "evidence": "（示例）相关项目经验，请在设置里的“能力证据”改成你自己的",
        "weight": 20,
        "confirmed": True,
    },
    {
        "name": "用户研究与反馈迭代",
        "terms": ["用户研究", "用户调研", "用户反馈", "用户需求", "访谈", "体验优化", "用户路径"],
        "evidence": "（示例）用户研究或反馈整理经验，请在设置里的“能力证据”改成你自己的",
        "weight": 14,
        "confirmed": True,
    },
    {
        "name": "UI/UX 与原型",
        "terms": ["Figma", "UI/UX", "UIUX", "原型", "交互", "用户流程", "高保真"],
        "evidence": "（示例）原型或交互设计经验，请在设置里的“能力证据”改成你自己的",
        "weight": 14,
        "confirmed": True,
    },
    {
        "name": "AI Coding 与自动化",
        "terms": ["AI Coding", "Vibe Coding", "Cursor", "Codex", "Python", "自动化", "工作流", "低代码", "API"],
        "evidence": "（示例）编程或自动化经验，请在设置里的“能力证据”改成你自己的",
        "weight": 13,
        "confirmed": True,
    },
    {
        "name": "内容/用户/产品运营",
        "terms": ["内容运营", "用户运营", "产品运营", "社群", "内容生产", "内容分发", "AIGC"],
        "evidence": "（示例）内容或用户运营经验，请在设置里的“能力证据”改成你自己的",
        "weight": 12,
        "confirmed": True,
    },
    {
        "name": "英文与海外信息检索",
        "terms": ["英语", "英文", "海外", "出海", "IELTS", "雅思"],
        "evidence": "（示例）英文资料整理能力，请在设置里的“能力证据”改成你自己的",
        "weight": 9,
        "confirmed": True,
    },
    {
        "name": "数据分析与指标",
        "terms": ["数据分析", "指标体系", "埋点", "漏斗", "SQL", "SPSS", "留存", "转化率"],
        "gap": "数据分析、指标或埋点的可展示项目证据较少",
        "weight": 15,
        "confirmed": False,
    },
    {
        "name": "增长与商业化",
        "terms": ["增长", "商业化", "付费", "订阅", "转化", "营收", "支付", "对账"],
        "gap": "增长、付费转化或商业化结果证据较少",
        "weight": 14,
        "confirmed": False,
    },
    {
        "name": "深度工程/模型开发",
        "terms": ["模型训练", "算法开发", "后端开发", "Java", "C++", "向量数据库", "微调"],
        "gap": "深度工程、模型训练或后端开发不是当前主要经验",
        "weight": 18,
        "confirmed": False,
    },
]

MATCH_SCORE_VERSION = "generic-profile-v1"


def normalize_text(value: str) -> str:
    translated = (value or "").translate(BOSS_DIGIT_TRANSLATION)
    translated = re.sub(r"[\ue000-\uf8ff]", "", translated)
    return re.sub(r"\s+", " ", translated).strip()


def combined_text(job: dict[str, Any]) -> str:
    parts = [
        str(job.get("title", "")),
        str(job.get("company", "")),
        str(job.get("card_text", "")),
        str(job.get("detail_text", "")),
        str(job.get("jd", "")),
        str(job.get("raw_text", "")),
        " ".join(str(v) for v in (job.get("extracted") or {}).values() if not isinstance(v, list)),
    ]
    return normalize_text(" ".join(parts))


def contains_any(text: str, terms: list[str]) -> list[str]:
    hits = []
    lowered = text.lower()
    for term in terms:
        if not term:
            continue
        if term == "地推":
            if re.search(r"(?<!落)地推", text):
                hits.append(term)
            continue
        if term.lower() in lowered:
            hits.append(term)
    return hits


def detect_direction(text: str) -> list[str]:
    directions: list[str] = []
    direction_terms = [
        ("AI产品", ["AI产品", "AI 产品", "产品经理", "产品实习", "AI应用", "AI 应用"]),
        ("Agent/RAG", ["Agent", "智能体", "RAG", "知识库", "Prompt", "问答"]),
        ("AI Coding", ["AI Coding", "Vibe Coding", "Cursor", "Codex", "Claude", "代码", "前端", "Python"]),
        ("内容/AIGC", ["AIGC", "内容", "小红书", "抖音", "内容分发", "推荐", "搜索", "账号"]),
        ("运营", ["产品运营", "用户运营", "内容运营", "用户反馈", "社群", "增长"]),
        ("自动化", ["自动化", "工作流", "批量", "低代码", "API"]),
        ("英语/海外", ["英语", "海外", "出海", "英文", "IELTS", "雅思"]),
    ]
    for name, terms in direction_terms:
        if contains_any(text, terms):
            directions.append(name)
    return directions


def detect_schedule_issues(text: str, config: dict[str, Any]) -> tuple[list[str], list[str]]:
    screening = config.get("screening", {})
    reasons: list[str] = []
    risks: list[str] = []

    hard_terms = contains_any(text, screening.get("hard_skip_terms", []))
    if hard_terms:
        reasons.append("工作时间不符合要求：" + "、".join(hard_terms[:4]))

    if re.search(r"(每周|一周|周).{0,4}(6|六).{0,3}(天|日)", text):
        reasons.append("要求每周 6 天到岗")
    if re.search(r"(5|五)\s*[-~—至到]\s*(6|六)\s*(天|日)", text):
        reasons.append("到岗时间包含 6 天")

    if contains_any(text, screening.get("risk_terms", [])):
        risks.append("每周 5 天到岗可接受，但需确认双休")

    if screening.get("require_weekends_off", True):
        if "双休" in text and not contains_any(text, ["单双休", "大小周", "单休"]):
            pass
        elif contains_any(text, ["周末", "休息"]):
            risks.append("需确认是否双休")
        else:
            risks.append("未看到明确双休，需人工确认")

    return reasons, risks


def classify_job(job: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    text = combined_text(job)
    screening = config.get("screening", {})
    directions = detect_direction(text)
    reasons: list[str] = []
    risks: list[str] = []

    location_decision, location_reason = classify_location(job, config)
    if location_decision == "skip":
        reasons.append(location_reason)
    elif location_decision == "caution":
        risks.append(location_reason)

    skip_terms = contains_any(text, screening.get("skip_role_keywords", []))
    if skip_terms:
        reasons.append("岗位方向不适合：" + "、".join(skip_terms[:4]))

    if re.search(r"(硕士|研究生).{0,6}(及以上|以上|学历)", text) and "本科" not in text:
        reasons.append("学历要求可能偏硕士/研究生")
    elif re.search(r"(硕士|研究生).{0,8}优先", text):
        risks.append("硕士/研究生优先，需人工确认本科是否可投")

    if re.search(r"([3-9]|[一二三四五六七八九])\s*年.{0,6}(经验|工作经验)", text):
        reasons.append("经验要求偏高")

    preferred_hits = contains_any(text, screening.get("preferred_keywords", []))
    score = len(set(preferred_hits)) + len(directions) * 2
    quality = job.get("quality") or {}
    if quality and not quality.get("complete_jd", True):
        risks.append("JD 读取不完整，需人工确认")

    if reasons:
        decision = "skip"
    elif score >= 5:
        decision = "apply"
    elif score >= 2:
        decision = "caution"
        if not risks:
            risks.append("相关但需要人工确认岗位是否足够产品/AI")
    else:
        decision = "skip"
        reasons.append("与 AI 产品 / Agent / UIUX / 内容分发方向相关度低")

    result = {
        "decision": decision,
        "directions": directions,
        "score": score,
        "matched_keywords": sorted(set(preferred_hits)),
        "reasons": reasons,
        "risks": dedupe(risks),
        "location_decision": location_decision,
    }
    result.update(score_job_match(job, result, (config.get("candidate_profile") or {}).get("evidence", "")))
    return result


def score_job_match(job: dict[str, Any], screening: dict[str, Any] | None = None, evidence: str = "") -> dict[str, Any]:
    """基于已确认的简历/项目证据计算 0-100 匹配分。

    这是可解释的排序分，不是面试成功概率。
    """
    text = combined_text(job)
    screening = screening or {}
    decision = str(screening.get("decision") or "caution")
    directions = list(screening.get("directions") or detect_direction(text))

    required: list[dict[str, Any]] = []
    matched_evidence: list[str] = []
    capability_gaps: list[str] = []
    evidence_lines = [line.strip() for line in str(evidence or "").splitlines() if line.strip()]
    confirmed = set()
    for rule in MATCH_CAPABILITIES:
        if not contains_any(text, list(rule["terms"])):
            continue
        required.append(rule)
        matching_lines = [line for line in evidence_lines if contains_any(line, list(rule["terms"]))]
        if matching_lines:
            matched_evidence.extend(matching_lines)
            confirmed.add(rule["name"])
        elif not evidence_lines and rule.get("confirmed"):
            matched_evidence.append(str(rule["evidence"]))
            confirmed.add(rule["name"])
        else:
            capability_gaps.append(str(rule.get("gap") or f"缺少{rule['name']}的资料证据"))

    total_weight = sum(int(rule["weight"]) for rule in required)
    matched_weight = sum(int(rule["weight"]) for rule in required if rule["name"] in confirmed)
    coverage_points = round(45 * matched_weight / total_weight) if total_weight else 0

    if any(direction in directions for direction in ["AI产品", "Agent/RAG"]):
        direction_points = 25
    elif any(direction in directions for direction in ["运营", "内容/AIGC", "自动化", "AI Coding"]):
        direction_points = 20
    elif "英语/海外" in directions:
        direction_points = 14
    else:
        direction_points = 6

    matched_names = confirmed
    if "Agent / RAG / 知识库" in matched_names or "用户研究与反馈迭代" in matched_names:
        project_points = 20
    elif "AI Coding 与自动化" in matched_names or "内容/用户/产品运营" in matched_names:
        project_points = 16
    elif "UI/UX 与原型" in matched_names or "AI 产品与需求分析" in matched_names:
        project_points = 14
    elif matched_names:
        project_points = 10
    else:
        project_points = 0

    feasibility_points = {"apply": 10, "caution": 6, "skip": 0, "sent": 10}.get(decision, 4)
    score = direction_points + coverage_points + project_points + feasibility_points
    if decision == "skip":
        score = min(score, 39)
    quality = job.get("quality") or {}
    if quality and not quality.get("complete_jd", True):
        score = min(score, 49)
        capability_gaps.append("JD 读取不完整，暂时无法准确评估")
    score = max(0, min(100, int(score)))
    level = "high" if score >= 75 else "medium" if score >= 50 else "low"

    if not required:
        capability_gaps.append("未识别出与当前项目经验直接对应的核心要求")
    return {
        "match_score": score,
        "match_level": level,
        "matched_evidence": dedupe(matched_evidence)[:4],
        "capability_gaps": dedupe(capability_gaps)[:3],
        "required_capabilities": [str(rule["name"]) for rule in required],
        "score_version": MATCH_SCORE_VERSION,
    }


def sort_jobs_by_match(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """优先按匹配分排序，同分时新岗位在前，已投递在最后。"""
    novelty_rank = {"new": 0, "jd_changed": 1, "seen_before": 2}

    def sort_key(job: dict[str, Any]) -> tuple[int, int, int, str]:
        screening = job.get("screening") or {}
        sent = 1 if job.get("contact_status") == "sent" or screening.get("decision") == "sent" else 0
        return (
            sent,
            -int(screening.get("match_score") or 0),
            novelty_rank.get(str(job.get("novelty") or ""), 3),
            str(job.get("company") or ""),
        )

    return sorted(jobs, key=sort_key)


def classify_location(job: dict[str, Any], config: dict[str, Any]) -> tuple[str, str]:
    screening = config.get("screening", {}).get("location_screening", {})
    if not screening.get("enabled", False):
        return "disabled", "未启用地点限制"
    extracted = job.get("extracted") or {}
    location = str(extracted.get("location") or "").strip()
    text = combined_text(job)
    if not location:
        for candidate in ["深圳", "广州", "北京", "上海", "杭州", "成都", "武汉", "南京", "苏州", "远程"]:
            if candidate in text:
                location = candidate
                break
    if not location:
        return "caution", "工作地点无法识别"
    if location == "远程":
        return ("allowed", "远程办公") if screening.get("allow_remote") else ("skip", "远程地点不符合配置")
    for value in screening.get("excluded", []):
        if value and value in location:
            return "skip", f"工作地点被排除：{location}"
    allowed = screening.get("allowed", [])
    if allowed and any(value in location for value in allowed):
        return "allowed", f"工作地点符合：{location}"
    return "skip", f"工作地点不在允许范围：{location}"


def dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


def generate_greeting(job: dict[str, Any], config: dict[str, Any]) -> str:
    fixed_greeting = str(config.get("greeting_text") or "").strip()
    if config.get("greeting_mode") == "fixed" and fixed_greeting:
        return fixed_greeting
    directions = detect_direction(combined_text(job))
    template_greeting = generate_template_greeting(job, config, directions)
    if template_greeting:
        return template_greeting
    title = str(job.get("title") or "该岗位")
    evidence = str((config.get("candidate_profile") or {}).get("evidence") or "").strip()
    middle = evidence or "（示例）相关项目经验，请在设置里的“能力证据”改成你自己的。"
    return f"您好，我对该方向比较感兴趣。看到{title}与我的背景较相关，{middle}期待沟通。"

def generate_template_greeting(job: dict[str, Any], config: dict[str, Any], directions: list[str]) -> str:
    templates = [str(value).strip() for value in config.get("greeting_templates", []) if str(value).strip()]
    if not templates:
        return ""
    profile = config.get("candidate_profile") or {}
    screening = job.get("screening") or {}
    matched_evidence = "、".join((screening.get("matched_evidence") or [])[:2])
    profile_evidence = str((config.get("candidate_profile") or {}).get("evidence") or "").strip()
    if profile_evidence:
        matched_evidence = profile_evidence
    if not matched_evidence:
        matched_evidence = "、".join(directions[:2]) or "相关项目经历"
    identity = str(profile.get("identity") or "").strip() or "一名对该方向感兴趣的候选人"
    availability = str(profile.get("availability") or "").strip()
    target = config.get("active_target") or {}
    values = {
        "identity": identity,
        "availability": availability,
        "target_name": str(target.get("name") or "该方向"),
        "job_title": str(job.get("title") or "该岗位"),
        "company": str(job.get("company") or "贵司"),
        "matched_evidence": matched_evidence,
    }
    for template in templates:
        try:
            greeting = template.format(**values).strip()
        except (KeyError, ValueError):
            continue
        if greeting:
            return greeting[:500]
    return ""


def build_history_profile(items: list[dict[str, Any]]) -> dict[str, Any]:
    direction_counter: Counter[str] = Counter()
    keyword_counter: Counter[str] = Counter()
    for item in items:
        text = normalize_text(str(item.get("text", "")))
        for direction in detect_direction(text):
            direction_counter[direction] += 1
        for keyword in re.findall(r"[A-Za-z][A-Za-z+/ ]{1,20}|[\u4e00-\u9fff]{2,8}", text):
            if keyword in {"公司", "岗位", "职位", "沟通", "招聘"}:
                continue
            keyword_counter[keyword] += 1
    return {
        "directions": direction_counter.most_common(),
        "keywords": keyword_counter.most_common(30),
        "count": len(items),
    }


def build_outreach_plan(scanned_jobs: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    plan = []
    for job in scanned_jobs:
        screening = job.get("screening") or classify_job(job, config)
        if screening.get("decision") == "skip":
            continue
        item = dict(job)
        item["screening"] = screening
        item["greeting"] = generate_greeting(item, config)
        plan.append(item)
    return plan


def summarize_decisions(jobs: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    buckets = {"apply": [], "caution": [], "skip": []}
    for job in jobs:
        screening = job.get("screening") or classify_job(job, config)
        enriched = dict(job)
        enriched["screening"] = screening
        buckets[screening["decision"]].append(enriched)
    return {
        "summary": {key: len(value) for key, value in buckets.items()},
        "apply": buckets["apply"],
        "caution": buckets["caution"],
        "skip": buckets["skip"],
    }
