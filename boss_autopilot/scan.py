"""多关键词扫描驱动（v1.3 新增）。

解决"每次扫描出来的职位都差不多"的问题：
1. 用配置里的一组关键词分别搜索，结果合并去重，而不是永远搜同一个词。
2. 两段式扫描：先在列表页滚动收集卡片链接，再统一打开详情页读 JD，
   避免"跳回列表页被重置到顶部"导致只能扫到第一屏。
3. 用 scan_registry.json 记住看过的岗位，旧岗位不再打开详情页，
   并标记为 seen_before，界面上默认隐藏。
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .boss import BossAutopilot
from .jd import extract_job, fallback_requirements_to_full_jd
from .rules import classify_job, sort_jobs_by_match
from .state import StateStore
from .storage import read_json, write_json


def _norm_match(value: str) -> str:
    return "".join(str(value or "").lower().split())


def _history_matches_job(job: dict[str, Any], history_items: list[dict[str, Any]]) -> bool:
    """判断岗位是否已经出现在聊天历史里（公司名 + 岗位名都能对上）。"""
    company = _norm_match(job.get("company", ""))
    title = _norm_match(job.get("title", ""))
    if not company or not title:
        return False
    for item in history_items:
        text = _norm_match(item.get("text", ""))
        if company in text and title in text:
            return True
    return False


def set_query_params(url: str, params: dict[str, str]) -> str:
    """在 URL 上设置/替换查询参数，其他参数原样保留。"""
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update(params)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def build_search_urls(config: dict[str, Any], current_url: str = "") -> list[tuple[str, str]]:
    """生成本次扫描要访问的搜索 URL 列表，返回 (url, 关键词) 元组。

    - 如果用户当前停留在 BOSS 岗位搜索页，就以当前 URL 为模板，
      保留用户手动选的所有筛选条件，只替换搜索关键词。
    - 否则用配置里的城市和经验条件拼 URL。
    - 关键词列表为空时，只返回一个 URL（保持旧行为）。
    """
    keywords = [str(kw).strip() for kw in (config.get("search_keywords") or []) if str(kw).strip()]
    current_url = str(current_url or "")

    if "/web/geek/jobs" in current_url:
        # 用户已经手动筛选过，尊重当前页面的全部条件
        template = current_url
        base_params: dict[str, str] = {}
    else:
        template = str(config.get("target_url") or "https://www.zhipin.com/web/geek/jobs")
        base_params = {}
        if str(config.get("search_city_code", "")).strip():
            base_params["city"] = str(config["search_city_code"]).strip()
        if str(config.get("search_experience_codes", "")).strip():
            base_params["experience"] = str(config["search_experience_codes"]).strip()

    if not keywords:
        url = set_query_params(template, base_params) if base_params else template
        return [(url, "")]

    urls: list[tuple[str, str]] = []
    for keyword in keywords:
        params = dict(base_params)
        params["query"] = keyword
        urls.append((set_query_params(template, params), keyword))
    return urls


def scan_with_keywords(
    bot: BossAutopilot,
    config: dict[str, Any],
    state: StateStore,
    history_items: list[dict[str, Any]],
    current_url: str = "",
    total_limit: int | None = None,
    should_stop: Callable[[], bool] | None = None,
    on_detail: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """执行一次完整的多关键词扫描，返回带 novelty 标记的岗位列表。"""
    if should_stop and should_stop():
        return {
            "jobs": [],
            "search_urls": [],
            "keywords": [],
            "latest_selected": False,
            "stopped_early": True,
        }
    registry_path = Path(config["artifact_paths"]["scan_registry"])
    registry: dict[str, Any] = read_json(registry_path) if registry_path.exists() else {}

    search_urls = build_search_urls(config, current_url)
    per_keyword_limit = max(1, int(config.get("scan_limit_per_keyword", 15)))
    if total_limit is None:
        total_limit = min(int(config.get("scan_limit_per_run", 100)), 100)
    detail_limit = max(1, int(config.get("scan_detail_limit", 40)))

    # ===== 第一段：每个关键词搜索一次，只在列表页收集卡片，不进详情页 =====
    all_cards: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    latest_selected = False
    for url, keyword in search_urls:
        if should_stop and should_stop():
            break
        if len(all_cards) >= total_limit:
            break
        try:
            bot.navigate(url)
            bot.wait_for_cards()
            # 尝试切换"最新发布"排序；找不到按钮就跳过，不影响主流程
            if bot.select_latest_sort():
                latest_selected = True
                bot.wait_ready()
                bot.wait_for_cards()
        except Exception:
            continue
        for card in bot.collect_card_links(per_keyword_limit, should_stop=should_stop):
            if should_stop and should_stop():
                break
            cid = str(card.get("canon_id") or card.get("job_key") or "")
            if not cid or cid in seen_ids:
                continue  # 不同关键词搜到同一个岗位，只留一份
            seen_ids.add(cid)
            card["source_query"] = keyword
            all_cards.append(card)
            if len(all_cards) >= total_limit:
                break
        if should_stop and should_stop():
            break

    # ===== 第二段：只给"没看过的岗位"打开详情页读完整 JD =====
    skip_detail_ids: set[str] = set()
    for card in all_cards:
        cid = str(card.get("canon_id") or card.get("job_key") or "")
        # 新旧两种标识都查一遍，兼容升级前登记过的岗位
        previous = registry.get(cid) or registry.get(str(card.get("job_key", ""))) or {}
        if previous.get("complete_jd"):
            skip_detail_ids.add(cid)

    jobs = bot.fetch_job_details(
        all_cards,
        skip_detail_ids=skip_detail_ids,
        detail_limit=detail_limit,
        should_stop=should_stop,
        **({"on_detail": on_detail} if on_detail else {}),
    )

    # 扫完回到第一个搜索页，让浏览器停在正常状态
    if search_urls:
        try:
            bot.navigate(search_urls[0][0])
        except Exception:
            pass

    # ===== 整理结果：筛选分类、去重状态、novelty 标记、更新登记 =====
    now = datetime.now().astimezone()
    normalized: list[dict[str, Any]] = []
    for raw in jobs:
        job = extract_job(raw, config)
        job["canon_id"] = str(raw.get("canon_id", ""))
        job["source_query"] = str(raw.get("source_query", ""))
        job["screening"] = classify_job(job, config)
        job["contact_status"] = "new"
        job_id = str(job.get("job_id") or "")
        if (job_id and state.has(job_id)) or (job["canon_id"] and state.has(job["canon_id"])):
            # 本地账本有 sent/verified_sent 记录 → 确认投过，锁死不可再选
            job["contact_status"] = "sent"
            job["screening"]["decision"] = "sent"
            job["screening"].setdefault("reasons", []).append("本地账本记录已投递")
        elif _history_matches_job(job, history_items):
            # v1.5：聊天记录只说明"建立过沟通"（点过立即沟通就会有记录），
            # 不等于投过材料。保留原筛选结论，允许用户手动勾选补投，
            # 发送时会按消息证据只补发缺失的材料。
            job["contact_status"] = "contacted"
            job["screening"].setdefault("reasons", []).append("检测到聊天记录：可能只建立过沟通未发材料，勾选后只补发缺失项")

        identity = job["canon_id"] or job_id
        fingerprint = hashlib.sha1(
            f"{job.get('title', '')}|{job.get('company', '')}|{job.get('raw_text', '')}".encode("utf-8")
        ).hexdigest()
        previous = registry.get(identity) or registry.get(job_id) or {}
        detail_skipped = str(raw.get("detail_skipped", ""))

        if detail_skipped == "seen_before":
            # 没有重新读 JD，直接沿用登记里的信息
            novelty = "seen_before"
            first_seen = previous.get("first_seen", now.isoformat())
            fingerprint = previous.get("fingerprint", fingerprint)
            if not job.get("company") and previous.get("company"):
                job["company"] = previous["company"]
            if not job.get("title") and previous.get("title"):
                job["title"] = previous["title"]
            if previous.get("raw_text"):
                job["raw_text"] = previous["raw_text"]
                job["extracted"] = previous.get("extracted", job.get("extracted", {}))
                job["quality"] = previous.get("quality", job.get("quality", {}))
                requirements, used_fallback = fallback_requirements_to_full_jd(
                    (job.get("extracted") or {}).get("requirements"),
                    str(job.get("raw_text") or ""),
                )
                job.setdefault("extracted", {})["requirements"] = requirements
                if used_fallback:
                    job.setdefault("quality", {})["requirements_fallback_to_full_jd"] = True
        elif not previous:
            novelty = "new"
            first_seen = now.isoformat()
        elif previous.get("fingerprint") != fingerprint:
            novelty = "jd_changed"
            first_seen = previous.get("first_seen", now.isoformat())
        else:
            novelty = "seen_before"
            first_seen = previous.get("first_seen", now.isoformat())

        job["novelty"] = novelty
        job["first_seen"] = first_seen
        job["last_seen"] = now.isoformat()

        # seen_before 岗位刚在上面补回了历史完整 JD，需重新计算匹配分。
        contact_status = str(job.get("contact_status") or "new")
        job["screening"] = classify_job(job, config)
        if contact_status == "sent":
            job["screening"]["decision"] = "sent"
            job["screening"].setdefault("reasons", []).append("本地账本记录已投递")
        elif contact_status == "contacted":
            job["screening"].setdefault("reasons", []).append(
                "检测到聊天记录：可能只建立过沟通未发材料，勾选后只补发缺失项"
            )

        # 详情页额度用完的新岗位不写入登记，下次扫描还能当新岗位补读 JD
        if identity and detail_skipped != "detail_budget_exhausted":
            registry[identity] = {
                "fingerprint": fingerprint,
                "first_seen": first_seen,
                "last_seen": now.isoformat(),
                "company": job.get("company", ""),
                "title": job.get("title", ""),
                "raw_text": job.get("raw_text", ""),
                "extracted": job.get("extracted", {}),
                "quality": job.get("quality", {}),
                "complete_jd": bool((job.get("quality") or {}).get("complete_jd")),
            }
        # 话术必须在用户勾选后手动点击“生成打招呼用语”才生成。
        job["greeting"] = ""
        normalized.append(job)

    write_json(registry_path, registry)
    normalized = sort_jobs_by_match(normalized)
    return {
        "jobs": normalized,
        "search_urls": [url for url, _ in search_urls],
        "keywords": [keyword for _, keyword in search_urls if keyword],
        "latest_selected": latest_selected,
        "collected_cards": len(all_cards),
        "detail_skipped_count": len(skip_detail_ids),
        "stopped_early": bool(should_stop and should_stop()),
    }
