from __future__ import annotations

import argparse
import json
from typing import Any
from pathlib import Path

from .boss import BossAutopilot
from .browser import connect_to_page, connect_to_zhipin, ensure_chrome, get_zhipin_page
from .config import DATA_DIR, load_config, validate_materials
from .jd import extract_job
from .rules import build_history_profile, build_outreach_plan, classify_job, generate_greeting, summarize_decisions
from .scan import scan_with_keywords
from .state import StateStore
from .storage import append_jsonl, read_json, write_json, write_jsonl
from .safety import HARD_DAILY_SEND_LIMIT, HARD_MAX_SEND_PER_RUN, clamp_limit


def _print_job_table(jobs: list[dict[str, Any]]) -> None:
    novelty_labels = {"new": "新", "jd_changed": "JD变化", "seen_before": "看过"}
    print("\n编号 | 状态       | 新旧   | 公司/岗位 | 地点 | 方向 | 原因")
    print("-" * 118)
    for index, job in enumerate(jobs, 1):
        screening = job.get("screening", {})
        status = job.get("contact_status") or screening.get("decision", "unknown")
        novelty = novelty_labels.get(str(job.get("novelty", "")), "-")
        location = (job.get("extracted") or {}).get("location") or "未知"
        direction = ",".join(screening.get("directions", [])) or "-"
        reason = "；".join(screening.get("reasons", []) + screening.get("risks", [])) or "-"
        label = f"{job.get('company') or '未知公司'}｜{job.get('title') or '未知岗位'}"
        print(f"{index:>2}   | {status:<10} | {novelty:<5} | {label[:28]:<28} | {location:<8} | {direction[:18]:<18} | {reason[:40]}")
        print(f"     JD: {(job.get('raw_text') or '')[:180]}")


def _parse_selection(raw: str, count: int) -> list[int]:
    selected: list[int] = []
    for piece in raw.replace("，", ",").split(","):
        piece = piece.strip()
        if not piece:
            continue
        if not piece.isdigit() or not 1 <= int(piece) <= count:
            raise ValueError(f"无效岗位编号：{piece}")
        selected.append(int(piece) - 1)
    return sorted(set(selected))


def _load_history_for_current_page(bot: BossAutopilot, config: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    bot.navigate(str(config["history_url"]))
    return bot.scan_history_items(limit)


def cmd_review_jobs(args: argparse.Namespace) -> int:
    config = load_config()
    scan_limit = min(args.limit or int(config.get("scan_limit_per_run", 100)), 100)
    client = connect_to_zhipin(config)
    try:
        state = StateStore(config["state_path"])
        bot = BossAutopilot(client, config, state)
        # 先记住用户当前停留的页面（可能带手动筛选条件），再去读聊天历史
        current_url = bot.evaluate("location.href") or ""
        history_items = _load_history_for_current_page(bot, config, 100)
        # 多关键词轮扫：不再强制跳到写死的 target_url 覆盖用户的手动筛选
        scan_result = scan_with_keywords(
            bot, config, state, history_items,
            current_url=current_url, total_limit=scan_limit,
        )
        normalized_jobs = scan_result["jobs"]
        for normalized in normalized_jobs:
            normalized["greeting"] = normalized.get("greeting") or ""
    finally:
        client.close()

    write_json(
        config["artifact_paths"]["job_scan"],
        {
            "source": "keyword_rotation_scan",
            "count": len(normalized_jobs),
            "jobs": normalized_jobs,
            "keywords": scan_result.get("keywords", []),
            "latest_selected": scan_result.get("latest_selected", False),
        },
    )
    write_json(config["artifact_paths"]["chat_history_keys"], {"count": len(history_items), "items": history_items})
    _print_job_table(normalized_jobs)

    # v1.5：contacted（有聊天记录）岗位允许手动选择补投，只有 sent（账本确认投过）不可选
    selectable = [job for job in normalized_jobs if job.get("screening", {}).get("decision") in {"apply", "caution"} and job.get("contact_status") != "sent"]
    print(f"\n可选择岗位：{len(selectable)}，已扫描：{len(normalized_jobs)}，历史沟通记录：{len(history_items)}")
    if not selectable:
        print("没有可选择岗位。")
        return 0
    if args.select:
        raw_selection = args.select
    else:
        raw_selection = input("请输入要投递的岗位编号（逗号分隔，直接回车取消）：").strip()
    if not raw_selection:
        print("已取消，本次不会发送。")
        return 0
    try:
        indexes = _parse_selection(raw_selection, len(normalized_jobs))
    except ValueError as exc:
        print(f"选择失败：{exc}")
        return 2
    selected = []
    for index in indexes:
        job = normalized_jobs[index]
        if job.get("screening", {}).get("decision") not in {"apply", "caution"} or job.get("contact_status") == "sent":
            print(f"跳过不可选岗位：{index + 1} {job.get('company')}｜{job.get('title')}")
            continue
        selected_item = dict(job)
        selected_item["greeting"] = generate_greeting(selected_item, config)
        selected.append(selected_item)
    write_json(config["artifact_paths"]["selected_jobs"], {"count": len(selected), "items": selected})
    print(f"已保存 {len(selected)} 个岗位到：{config['artifact_paths']['selected_jobs']}")
    print("下一步先运行 dry-run：python3 -m boss_autopilot.main apply-selected")
    return 0


def cmd_apply_selected(args: argparse.Namespace) -> int:
    config = load_config()
    selected_path = Path(config["artifact_paths"]["selected_jobs"])
    if not selected_path.exists():
        print("未找到选择结果，请先运行 review-jobs。")
        return 2
    errors = validate_materials(config, require_sendable=not config.get("dry_run", True))
    if errors:
        for error in errors:
            print(f"- {error}")
        return 2
    state = StateStore(config["state_path"])
    daily_limit = clamp_limit(config.get("daily_send_limit", HARD_DAILY_SEND_LIMIT), HARD_DAILY_SEND_LIMIT)
    remaining = state.remaining_today(daily_limit)
    payload = read_json(selected_path)
    items = payload.get("items", [])
    batch_limit = min(clamp_limit(args.batch_limit or config.get("send_limit_per_batch", 5), HARD_MAX_SEND_PER_RUN), clamp_limit(config.get("max_jobs_per_run", HARD_MAX_SEND_PER_RUN), HARD_MAX_SEND_PER_RUN), remaining)
    if len(items) > batch_limit:
        print(f"本次选择 {len(items)} 条，当前批次最多处理 {batch_limit} 条。请减少选择，或分批执行。")
        return 2
    if not items:
        print("选择结果为空。")
        return 0
    print(f"本次准备处理 {len(items)} 条，今日已发送 {state.sent_today()} 条，今日剩余 {remaining} 条。")
    if not args.yes:
        answer = input("请输入 CONFIRM 开始；其他输入取消：").strip()
        if answer != "CONFIRM":
            print("已取消，本次不会发送。")
            return 0

    client = connect_to_zhipin(config)
    bot = BossAutopilot(client, config, state)
    stats: dict[str, int] = {}
    try:
        # v1.5：不再用"聊天记录存在"做发送前拦截——点过立即沟通就会有记录，
        # 会把没发过材料的岗位误判成已投递。是否重复由 process_plan_item
        # 进聊天页后按消息证据逐项判断，已有的材料不会重发。
        for index, item in enumerate(items, 1):
            if state.sent_today() >= daily_limit:
                print(f"已达到每日 {daily_limit} 条本地上限，停止本次批次。")
                break
            result = bot.process_plan_item(item)
            append_jsonl(config["artifact_paths"]["run_log"], result)
            status = result["status"]
            stats[status] = stats.get(status, 0) + 1
            print(f"[{index}/{len(items)}] {result.get('company') or '未知公司'}｜{result.get('title') or '未知岗位'} -> {status}")
            if result.get("error"):
                print(f"  {result['error']}")
            if status in {"stopped", "stopped_by_security"}:
                break
            bot.sleep("delay_between_jobs")
    finally:
        client.close()
    print("[APPLY SELECTED DONE] " + json.dumps(stats, ensure_ascii=False))
    print(f"今日累计发送：{state.sent_today()}/{daily_limit}")
    return 0


def cmd_prepare(args: argparse.Namespace) -> int:
    config = load_config()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    launched = ensure_chrome(config)
    page = get_zhipin_page(config)
    client = connect_to_page(page, config)
    bot = BossAutopilot(client, config, StateStore(config["state_path"]))
    status = bot.status()
    client.close()
    print("[PREPARE] 浏览器已就绪")
    print(f"  新启动 Chrome : {'是' if launched else '否'}")
    print(f"  当前 URL      : {status.get('url') or page.get('url')}")
    print(f"  页面标题      : {status.get('title')}")
    print(f"  已加载卡片    : {status.get('card_count')}")
    print(f"  登录提示      : {'可能未登录/需扫码' if status.get('login_hint') else '未发现明显登录提示'}")
    print(f"  风险提示      : {'检测到验证码/安全验证提示' if status.get('stop_hint') else '未发现'}")
    print(f"  dry_run       : {config['dry_run']}")
    print(f"  max_jobs      : {config['max_jobs_per_run']}")
    print("\n请在弹出的 Chrome 里登录 BOSS，并手动完成城市、岗位、薪资、经验等筛选。筛好后先运行 probe，再运行 run。")
    return 0


def cmd_scan_history(args: argparse.Namespace) -> int:
    config = load_config()
    client = connect_to_zhipin(config)
    bot = BossAutopilot(client, config, StateStore(config["state_path"]))
    try:
        if not args.current_page:
            bot.navigate(str(config["history_url"]))
        items = bot.scan_history_items(args.limit)
        diagnostics = bot.chat_page_diagnostics()
    finally:
        client.close()

    payload = {
        "source_url": config["history_url"] if not args.current_page else "current_page",
        "items": items,
        "diagnostics": diagnostics,
        "profile": build_history_profile(items),
    }
    write_json(config["artifact_paths"]["history_snapshot"], payload)
    print(f"[SCAN HISTORY] 读取到 {len(items)} 条可能的历史沟通/岗位记录")
    print(f"输出文件：{config['artifact_paths']['history_snapshot']}")
    if not items:
        print("没有读到真实历史岗位。可能原因：")
        if diagnostics.get("empty_history_hint"):
            print("- 当前页面显示的是 BOSS 空状态提示，不是实际会话列表。")
        if diagnostics.get("login_hint"):
            print("- 当前页面可能还没有登录。")
        print("- 请先在 Chrome 里手动打开能看到左侧 Boss/岗位会话列表的页面，再运行：")
        print("  python3 -m boss_autopilot.main scan-history --current-page")
    print(json.dumps(payload["profile"], ensure_ascii=False, indent=2))
    return 0


def cmd_scan_jobs(args: argparse.Namespace) -> int:
    config = load_config()
    diagnostics: dict[str, Any] = {"command": "scan-jobs", "stage": "start"}
    client = None
    try:
        client = connect_to_zhipin(config)
        bot = BossAutopilot(client, config, StateStore(config["state_path"]))
        diagnostics["before_scan"] = bot.scan_page_diagnostics()
        diagnostics["stage"] = "scan"
        jobs = bot.scan_jobs(args.limit)
        diagnostics["after_scan"] = bot.scan_page_diagnostics()
    except Exception as exc:
        diagnostics["stage"] = diagnostics.get("stage", "unknown")
        diagnostics["error"] = str(exc)
        write_json(config["artifact_paths"]["diagnostics"], diagnostics)
        print("[SCAN JOBS ERROR] " + str(exc))
        print(f"诊断文件：{config['artifact_paths']['diagnostics']}")
        return 1
    finally:
        if client:
            client.close()

    normalized_jobs = []
    for job in jobs:
        normalized = extract_job(job, config)
        normalized["screening"] = classify_job(normalized, config)
        normalized_jobs.append(normalized)

    decisions = summarize_decisions(normalized_jobs, config)

    payload = {
        "source": "current_zhipin_jobs_page",
        "count": len(jobs),
        "jobs": normalized_jobs,
    }
    write_json(config["artifact_paths"]["job_scan"], payload)
    write_jsonl(config["artifact_paths"]["raw_jobs"], jobs)
    write_jsonl(config["artifact_paths"]["normalized_jobs"], normalized_jobs)
    write_json(config["artifact_paths"]["job_decisions"], decisions)
    write_json(config["artifact_paths"]["diagnostics"], diagnostics)

    print(f"[SCAN JOBS] 扫描 {len(jobs)} 个岗位")
    print(f"输出文件：{config['artifact_paths']['job_scan']}")
    print(f"原始 JD：{config['artifact_paths']['raw_jobs']}")
    print(f"结构化 JD：{config['artifact_paths']['normalized_jobs']}")
    print(f"决策结果：{config['artifact_paths']['job_decisions']}")
    print(f"诊断文件：{config['artifact_paths']['diagnostics']}")
    print("结果统计：" + json.dumps(decisions["summary"], ensure_ascii=False))
    for index, job in enumerate(normalized_jobs[: args.show], 1):
        screening = job["screening"]
        print(f"\n{index}. {job.get('company') or '未知公司'}｜{job.get('title') or '未知岗位'}｜{screening['decision']}")
        extracted = job.get("extracted", {})
        print(
            "字段："
            + " / ".join(
                value
                for value in [
                    extracted.get("location"),
                    extracted.get("salary"),
                    extracted.get("education"),
                    extracted.get("intern_days"),
                    extracted.get("weekend"),
                ]
                if value
            )
        )
        if screening.get("directions"):
            print("方向：" + "、".join(screening["directions"]))
        if screening.get("reasons"):
            print("原因：" + "；".join(screening["reasons"]))
        if screening.get("risks"):
            print("风险：" + "；".join(screening["risks"]))
    return 0


def cmd_preview_greetings(args: argparse.Namespace) -> int:
    config = load_config()
    scan_path = Path(config["artifact_paths"]["job_scan"])
    if not scan_path.exists():
        print(f"未找到岗位扫描结果：{scan_path}")
        print("请先运行：python3 -m boss_autopilot.main scan-jobs")
        return 2

    scan_payload = read_json(scan_path)
    jobs = scan_payload.get("jobs", [])
    plan = build_outreach_plan(jobs, config)
    payload = {
        "count": len(plan),
        "items": plan,
    }
    write_json(config["artifact_paths"]["outreach_plan"], payload)
    print(f"[PREVIEW] 生成 {len(plan)} 个可投/谨慎岗位的话术")
    print(f"输出文件：{config['artifact_paths']['outreach_plan']}")
    for index, item in enumerate(plan[: args.show], 1):
        screening = item["screening"]
        print(f"\n{index}. {item.get('company') or '未知公司'}｜{item.get('title') or '未知岗位'}｜{screening['decision']}")
        if screening.get("risks"):
            print("风险：" + "；".join(screening["risks"]))
        print(item["greeting"])
    return 0


def cmd_run_plan(args: argparse.Namespace) -> int:
    config = load_config()
    plan_path = Path(args.plan or config["artifact_paths"]["outreach_plan"])
    if not plan_path.exists():
        print(f"未找到投递计划：{plan_path}")
        print("请先运行：python3 -m boss_autopilot.main preview-greetings")
        return 2

    errors = validate_materials(config, require_sendable=not config.get("dry_run", True))
    if errors:
        print("[CONFIG ERROR]")
        for error in errors:
            print(f"- {error}")
        return 2
    if not config.get("dry_run", True) and not args.yes:
        print("当前 dry_run=False，将按 outreach_plan.json 真实发送。请确认后使用：python3 -m boss_autopilot.main run-plan --yes")
        return 2

    payload = read_json(plan_path)
    items = payload.get("items", [])
    items = items[:clamp_limit(config.get("max_jobs_per_run", HARD_MAX_SEND_PER_RUN), HARD_MAX_SEND_PER_RUN)]
    if args.limit:
        items = items[: args.limit]
    if not items:
        print("投递计划为空。")
        return 0

    client = connect_to_zhipin(config)
    state = StateStore(config["state_path"])
    bot = BossAutopilot(client, config, state)
    stats: dict[str, int] = {}
    try:
        for index, item in enumerate(items, 1):
            result = bot.process_plan_item(item)
            append_jsonl(config["artifact_paths"]["run_log"], result)
            status = result["status"]
            stats[status] = stats.get(status, 0) + 1
            print(f"[{index}/{len(items)}] {result.get('company') or '未知公司'}｜{result.get('title') or '未知岗位'} -> {status}")
            if result.get("error"):
                print(f"  {result['error']}")
            if status == "stopped":
                break
    finally:
        client.close()

    print("[RUN PLAN DONE] " + json.dumps(stats, ensure_ascii=False))
    print(f"运行日志：{config['artifact_paths']['run_log']}")
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    config = load_config()
    client = connect_to_zhipin(config)
    bot = BossAutopilot(client, config, StateStore(config["state_path"]))
    probe = bot.probe()
    client.close()
    print(json.dumps(probe, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    config = load_config()
    errors = validate_materials(config, require_sendable=not config.get("dry_run", True))
    if errors:
        print("[CONFIG ERROR]")
        for error in errors:
            print(f"- {error}")
        return 2
    if not config.get("dry_run", True) and not args.yes:
        print("当前 dry_run=False，将真实发送打招呼、作品集链接和/或简历图片。请确认后使用：python3 -m boss_autopilot.main run --yes")
        return 2
    client = connect_to_zhipin(config)
    state = StateStore(config["state_path"])
    bot = BossAutopilot(client, config, state)
    try:
        stats = bot.run()
    finally:
        client.close()
    print("[DONE]")
    print(f"  sent    : {stats['sent']}")
    print(f"  dry_run : {stats['dry_run']}")
    print(f"  skipped : {stats['skipped']}")
    print(f"  failed  : {stats['failed']}")
    print(f"  total   : {state.total_sent()}")
    return 0


def cmd_reset_state(args: argparse.Namespace) -> int:
    config = load_config()
    path = Path(config["state_path"])
    if path.exists() and not args.yes:
        print(f"将清空去重账本：{path}")
        print("如确认清空，请使用：python3 -m boss_autopilot.main reset-state --yes")
        return 2
    path.unlink(missing_ok=True)
    print(f"已清空：{path}")
    return 0


def cmd_web(args: argparse.Namespace) -> int:
    from .web_console import serve

    serve(args.port, demo=args.demo)
    return 0


def cmd_record_flow(args: argparse.Namespace) -> int:
    from .flow_recorder import record_manual_flow

    config = load_config()
    client = connect_to_zhipin(config)
    try:
        bot = BossAutopilot(client, config, StateStore(config["state_path"]))
        output = args.output or config["artifact_paths"]["manual_flow_recording"]
        record_manual_flow(bot, output)
    finally:
        client.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="BOSS batch outreach autopilot")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("prepare", help="打开独立 Chrome，登录并手动筛选岗位").set_defaults(func=cmd_prepare)
    scan_history = sub.add_parser("scan-history", help="只读扫描已沟通过/聊天页岗位记录")
    scan_history.add_argument("--limit", type=int, default=40)
    scan_history.add_argument("--current-page", action="store_true", help="不跳转到 history_url，只扫描当前页")
    scan_history.set_defaults(func=cmd_scan_history)
    scan_jobs = sub.add_parser("scan-jobs", help="只读扫描当前岗位列表页并判断可投/谨慎/跳过")
    scan_jobs.add_argument("--limit", type=int, default=20)
    scan_jobs.add_argument("--show", type=int, default=10)
    scan_jobs.set_defaults(func=cmd_scan_jobs)
    review_jobs = sub.add_parser("review-jobs", aliases=["daily-review"], help="扫描当前岗位、去重并批量选择待投递岗位")
    review_jobs.add_argument("--limit", type=int, default=0, help="最多扫描岗位数，默认配置为 100")
    review_jobs.add_argument("--select", default="", help="非交互选择岗位编号，例如 1,3,5")
    review_jobs.set_defaults(func=cmd_review_jobs)
    apply_selected = sub.add_parser("apply-selected", aliases=["daily-apply"], help="按 review-jobs 保存的选择结果分批投递")
    apply_selected.add_argument("--batch-limit", type=int, default=0, help="本批最多处理数量，默认 5")
    apply_selected.add_argument("--yes", action="store_true", help="跳过 CONFIRM 交互确认；仍会执行配置和每日配额检查")
    apply_selected.set_defaults(func=cmd_apply_selected)
    preview = sub.add_parser("preview-greetings", help="基于 job_scan.json 生成定制打招呼预览")
    preview.add_argument("--show", type=int, default=10)
    preview.set_defaults(func=cmd_preview_greetings)
    run_plan = sub.add_parser("run-plan", help="按 outreach_plan.json 执行 dry run 或真实发送")
    run_plan.add_argument("--plan", default="")
    run_plan.add_argument("--limit", type=int, default=0)
    run_plan.add_argument("--yes", action="store_true", help="dry_run=False 时必须显式确认")
    run_plan.set_defaults(func=cmd_run_plan)
    sub.add_parser("probe", help="探测当前页面卡片、按钮、输入框和上传控件").set_defaults(func=cmd_probe)
    record_flow = sub.add_parser("record-flow", help="记录一次手动投递的页面结构和操作步骤")
    record_flow.add_argument("--output", default="", help="录制结果 JSON 路径")
    record_flow.set_defaults(func=cmd_record_flow)
    run_parser = sub.add_parser("run", help="按配置执行 dry run 或真实发送")
    run_parser.add_argument("--yes", action="store_true", help="dry_run=False 时必须显式确认")
    run_parser.set_defaults(func=cmd_run)
    reset_parser = sub.add_parser("reset-state", help="清空已投递去重账本")
    reset_parser.add_argument("--yes", action="store_true")
    reset_parser.set_defaults(func=cmd_reset_state)
    web_parser = sub.add_parser("web", help="启动本地网页投递控制台")
    web_parser.add_argument("--port", type=int, default=8765)
    web_parser.add_argument("--demo", action="store_true", help="使用虚构岗位数据启动隔离的演示预演模式")
    web_parser.set_defaults(func=cmd_web)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
