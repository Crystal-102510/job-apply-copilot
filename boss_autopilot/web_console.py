from __future__ import annotations

import json
import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .analysis_store import AnalysisStore, persist_analysis_jobs
from .application_board import add_followup, application_records
from .boss import BossAutopilot
from .config import load_config, validate_materials
from .friendly_errors import explain_error
from .jd import extract_job
from .materials import portfolio_message
from .job_catalog import load_job_catalog
from .rules import classify_job, generate_greeting
from .scan import scan_with_keywords
from .settings import public_settings_payload, save_user_settings
from .state import StateStore
from .storage import append_jsonl, read_json, read_jsonl, write_json
from .browser import connect_to_zhipin
from .safety import ENABLE_REAL_SEND, HARD_DAILY_SEND_LIMIT, HARD_MAX_SEND_PER_RUN, clamp_limit


WEB_DIR = Path(__file__).resolve().parent / "web"
HOST = "127.0.0.1"
PORT = 8765


class ConsoleState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.jobs: list[dict[str, Any]] = []
        self.selected: list[dict[str, Any]] = []
        self.scan_running = False
        self.running = False
        self.stop_event = threading.Event()
        self.run_log: list[dict[str, Any]] = []
        self.last_error = ""
        self.greetings_generated = False
        self.greetings_approved = False
        self.analysis_result: dict[str, Any] = {}


STATE = ConsoleState()


def json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def error_response(error: Any, status: int = 400, **extra: Any) -> tuple[dict[str, Any], int]:
    explained = explain_error(error)
    payload = {
        "error": explained["display"],
        "message": explained["message"],
        "error_title": explained["title"],
        "suggestions": explained["suggestions"],
    }
    payload.update(extra)
    return payload, status


def dashboard_payload() -> dict[str, Any]:
    config = load_config()
    with STATE.lock:
        jobs = list(STATE.jobs)
        run_log = list(STATE.run_log)
        source = "console_memory" if STATE.jobs else "disk_artifacts"
    jobs = load_job_catalog(config, jobs or None)
    if not run_log:
        run_log = read_jsonl(config["artifact_paths"]["run_log"])
    return {
        "jobs": jobs,
        "run_log": run_log,
        "source": source,
    }


def scan_jobs(should_stop=None) -> dict[str, Any]:
    config = load_config()
    if os.environ.get("BOSS_AUTOPILOT_DEMO") == "1":
        demo_path = Path(__file__).resolve().parent / "demo_data" / "demo_jobs.json"
        normalized = json.loads(demo_path.read_text(encoding="utf-8"))
        with STATE.lock:
            STATE.jobs, STATE.selected = normalized, []
            STATE.greetings_generated = STATE.greetings_approved = False
            STATE.last_error = ""
        write_json(config["artifact_paths"]["job_scan"], {"count": len(normalized), "jobs": normalized})
        return {"count": len(normalized), "jobs": normalized}
    state = StateStore(config["state_path"])
    client = connect_to_zhipin(config)
    try:
        bot = BossAutopilot(client, config, state)
        bot.assert_logged_in()
        # 先记住用户当前停留的页面（可能带手动筛选条件），再去读聊天历史
        current_url = bot.evaluate("location.href") or ""
        if should_stop and should_stop():
            normalized = []
            scan_result = {"jobs": [], "search_urls": [], "keywords": [], "latest_selected": False, "stopped_early": True}
        else:
            bot.navigate(str(config["history_url"]))
            bot.assert_logged_in()
            if should_stop and should_stop():
                normalized = []
                scan_result = {"jobs": [], "search_urls": [], "keywords": [], "latest_selected": False, "stopped_early": True}
            else:
                history_items = bot.scan_history_items(100)
                def publish_detail(raw):
                    job = extract_job(raw, config)
                    if not job.get("quality", {}).get("complete_jd"):
                        return
                    key = str(job.get("job_id") or "")
                    if not key:
                        return
                    job["canon_id"] = raw.get("canon_id")
                    job["screening"] = classify_job(job, config)
                    if state.has(key) or state.has(str(job["canon_id"])):
                        job["contact_status"] = "sent"
                        job["screening"]["decision"] = "sent"
                    with STATE.lock:
                        STATE.jobs = [item for item in STATE.jobs if str(item.get("job_id")) != key] + [job]

                # 多关键词轮扫 + 两段式扫描 + 旧岗位跳过，都在 scan_with_keywords 里完成
                scan_result = scan_with_keywords(
                    bot, config, state, history_items, current_url=current_url,
                    should_stop=should_stop, on_detail=publish_detail
                )
                normalized = scan_result["jobs"]
    finally:
        client.close()

    with STATE.lock:
        STATE.jobs = normalized
        STATE.selected = []
        STATE.greetings_generated = False
        STATE.greetings_approved = False
        STATE.last_error = ""
    analysis_result = persist_analysis_jobs(normalized, config)
    with STATE.lock:
        STATE.analysis_result = analysis_result
    write_json(
        config["artifact_paths"]["job_scan"],
        {
            "count": len(normalized),
            "jobs": normalized,
            "search_urls": scan_result.get("search_urls", []),
            "keywords": scan_result.get("keywords", []),
            "latest_selected": scan_result.get("latest_selected", False),
        },
    )
    return {"count": len(normalized), "jobs": normalized}


def assert_boss_logged_in() -> None:
    config = load_config()
    client = connect_to_zhipin(config)
    try:
        BossAutopilot(client, config, StateStore(config["state_path"])).assert_logged_in()
    finally:
        client.close()


def materials_payload() -> dict[str, Any]:
    config = load_config()
    greeting_mode = str(config.get("greeting_mode") or "jd_tailored")
    target = config.get("active_target") or {}
    return {
        "dry_run": bool(config.get("dry_run", True)),
        "send_mode": "dry_run" if config.get("dry_run", True) else "live",
        "active_target_name": str(target.get("name") or ""),
        "greeting_mode": greeting_mode,
        "greeting": (
            str(config.get("greeting_text", ""))
            if greeting_mode == "fixed"
            else "按每个岗位的完整 JD 自动微调，具体内容可在岗位行内预览。"
        ),
        "portfolio_url": str(config.get("portfolio_url", "")),
        "portfolio_message": portfolio_message(config),
        "daily_limit": clamp_limit(config.get("daily_send_limit", HARD_DAILY_SEND_LIMIT), HARD_DAILY_SEND_LIMIT),
        "real_send_enabled": ENABLE_REAL_SEND,
        "sent_today": StateStore(config["state_path"]).sent_today(),
    }


def selected_items(job_keys: list[str]) -> list[dict[str, Any]]:
    with STATE.lock:
        if not STATE.jobs:
            STATE.jobs = load_job_catalog(load_config())
        by_key = {str(job.get("job_id") or job.get("job_key")): job for job in STATE.jobs}
        selected = []
        for key in job_keys:
            job = by_key.get(str(key))
            if not job:
                continue
            # v1.5：contacted（有聊天记录）岗位允许勾选补投，只拦 sent（账本确认投过）
            if job.get("contact_status") == "sent":
                continue
            if job.get("screening", {}).get("decision") not in {"apply", "caution"}:
                continue
            selected_item = dict(job)
            selected_item["greeting"] = ""
            selected.append(selected_item)
        STATE.selected = selected
        STATE.greetings_generated = False
        STATE.greetings_approved = False
        return selected


def generate_selected_greetings() -> list[dict[str, Any]]:
    config = load_config()
    with STATE.lock:
        if not STATE.selected:
            raise ValueError("请先勾选岗位")
        generated: list[dict[str, Any]] = []
        for item in STATE.selected:
            next_item = dict(item)
            next_item["greeting"] = generate_greeting(next_item, config)
            generated.append(next_item)
        STATE.selected = generated
        STATE.greetings_generated = True
        STATE.greetings_approved = False
        return [greeting_payload(item) for item in generated]


def greeting_payload(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "job_id": str(item.get("job_id") or item.get("job_key") or ""),
        "company": str(item.get("company") or ""),
        "title": str(item.get("title") or ""),
        "greeting": str(item.get("greeting") or ""),
    }


def update_selected_greetings(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    updates = {
        str(item.get("job_id") or ""): str(item.get("greeting") or "").strip()
        for item in items
        if str(item.get("job_id") or "").strip()
    }
    with STATE.lock:
        if not STATE.greetings_generated:
            raise ValueError("请先生成打招呼用语")
        next_items: list[dict[str, Any]] = []
        for item in STATE.selected:
            job_id = str(item.get("job_id") or item.get("job_key") or "")
            greeting = updates.get(job_id, str(item.get("greeting") or "").strip())
            if not greeting:
                raise ValueError(f"{item.get('company', '')}｜{item.get('title', '')}的打招呼用语不能为空")
            next_item = dict(item)
            next_item["greeting"] = greeting
            next_items.append(next_item)
        STATE.selected = next_items
        STATE.greetings_approved = False
        return [greeting_payload(item) for item in next_items]


def approve_selected_greetings() -> list[dict[str, Any]]:
    with STATE.lock:
        if not STATE.greetings_generated or not STATE.selected:
            raise ValueError("请先生成打招呼用语")
        for item in STATE.selected:
            greeting = str(item.get("greeting") or "").strip()
            if not greeting:
                raise ValueError("存在空的打招呼用语，无法确认")
            if len(greeting) > 500:
                raise ValueError(f"{item.get('company', '')}的打招呼用语过长，请缩短后再确认")
        STATE.greetings_approved = True
        config = load_config()
        write_json(
            config["artifact_paths"]["selected_jobs"],
            {"count": len(STATE.selected), "approved": True, "items": STATE.selected},
        )
        return [greeting_payload(item) for item in STATE.selected]


def apply_selected() -> None:
    config = load_config()
    state = StateStore(config["state_path"])
    with STATE.lock:
        batch_limit = min(clamp_limit(config.get("send_limit_per_batch", 5), HARD_MAX_SEND_PER_RUN), clamp_limit(config.get("max_jobs_per_run", 5), HARD_MAX_SEND_PER_RUN), state.remaining_today(clamp_limit(config.get("daily_send_limit", 20), HARD_DAILY_SEND_LIMIT)))
        items = list(STATE.selected)[:batch_limit]
        STATE.run_log = []
        STATE.last_error = ""
    errors = validate_materials(config, require_sendable=not config.get("dry_run", True))
    if errors:
        with STATE.lock:
            STATE.last_error = explain_error("；".join(errors))["display"]
            STATE.running = False
        return

    client = None
    try:
        client = None if os.environ.get("BOSS_AUTOPILOT_DEMO") == "1" else connect_to_zhipin(config)
        bot = BossAutopilot(client, config, state)

        # v1.5：不再用"聊天记录存在"做发送前拦截——点过立即沟通就会有记录，
        # 会把没发过材料的岗位误判成已投递。是否重复由 process_plan_item
        # 进聊天页后按消息证据逐项判断，已有的材料不会重发。
        for item in items:
            if STATE.stop_event.is_set():
                break
            if state.sent_today() >= clamp_limit(config.get("daily_send_limit", 20), HARD_DAILY_SEND_LIMIT):
                break
            item = dict(item)
            screening = dict(item.get("screening") or {})
            screening["decision"] = "apply"  # 用户在界面中明确勾选，视为人工确认 caution
            item["screening"] = screening
            result = bot.process_plan_item(item)
            append_jsonl(config["artifact_paths"]["run_log"], result)
            with STATE.lock:
                STATE.run_log.append(result)
            bot.sleep("delay_between_jobs")
    except Exception as exc:
        with STATE.lock:
            STATE.last_error = explain_error(exc)["display"]
    finally:
        if client:
            client.close()
        with STATE.lock:
            STATE.running = False
            STATE.stop_event.clear()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_json(self, payload: Any, status: int = 200) -> None:
        body = json_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/dashboard-data":
            return self.send_json(dashboard_payload())
        if path == "/api/status":
            config = load_config()
            state = StateStore(config["state_path"])
            with STATE.lock:
                friendly = explain_error(STATE.last_error) if STATE.last_error else {}
                payload = {
                    "running": STATE.running,
                    "scan_running": STATE.scan_running,
                    "stop_requested": STATE.stop_event.is_set(),
                    "jobs_count": len(STATE.jobs),
                    "selected_count": len(STATE.selected),
                    "run_log": STATE.run_log,
                    "last_error": STATE.last_error,
                    "friendly_error": friendly,
                    "dry_run": config.get("dry_run", True),
                    "send_mode": "dry_run" if config.get("dry_run", True) else "live",
                    "daily_limit": clamp_limit(config.get("daily_send_limit", 20), HARD_DAILY_SEND_LIMIT),
                    "real_send_enabled": ENABLE_REAL_SEND,
                    "demo_mode": os.environ.get("BOSS_AUTOPILOT_DEMO") == "1",
                    "sent_today": state.sent_today(),
                    "greetings_generated": STATE.greetings_generated,
                    "greetings_approved": STATE.greetings_approved,
                    "analysis": STATE.analysis_result,
                }
            return self.send_json(payload)
        if path == "/api/settings":
            return self.send_json(public_settings_payload())
        if path == "/api/jobs":
            with STATE.lock:
                jobs = dashboard_payload()["jobs"]
                STATE.jobs = jobs
            return self.send_json({"jobs": jobs})
        if path == "/api/materials":
            return self.send_json(materials_payload())
        if path == "/api/applications":
            with STATE.lock:
                return self.send_json({"items": application_records(load_config())})
        if path == "/api/greetings":
            with STATE.lock:
                return self.send_json(
                    {
                        "generated": STATE.greetings_generated,
                        "approved": STATE.greetings_approved,
                        "items": [greeting_payload(item) for item in STATE.selected],
                    }
                )
        if path == "/api/analysis-summary":
            config = load_config()
            store = AnalysisStore(config["analysis_db_path"])
            try:
                return self.send_json(store.summary())
            finally:
                store.close()
        if path == "/api/run-log":
            with STATE.lock:
                return self.send_json({"items": STATE.run_log})
        assets = {
            "/": ("dashboard.html", "text/html"),
            "/index.html": ("dashboard.html", "text/html"),
            "/classic": ("index.html", "text/html"),
            "/dashboard.js": ("dashboard.js", "text/javascript"),
        }
        if path in assets:
            filename, content_type = assets[path]
            body = (WEB_DIR / filename).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.headers.get('Host')}":
            return self.send_json({"error": "请在本地控制台操作"}, 403)
        if path == "/api/connection":
            try:
                if os.environ.get("BOSS_AUTOPILOT_DEMO") != "1":
                    assert_boss_logged_in()
            except Exception as exc:
                payload, status = error_response(exc, 400, connected=False)
                return self.send_json(payload, status)
            return self.send_json({"connected": True})
        if path == "/api/applications":
            try:
                with STATE.lock:
                    return self.send_json({"saved": True, "record": add_followup(load_config(), self.read_json())})
            except ValueError as exc:
                return self.send_json({"error": str(exc)}, 400)
        if path == "/api/rematch":
            with STATE.lock:
                if STATE.scan_running or STATE.running:
                    return self.send_json({"error": "请等当前任务结束后再重新匹配"}, 409)
                config = load_config()
                jobs = load_job_catalog(config, STATE.jobs or None)
                for job in jobs:
                    job["screening"] = classify_job(job, config)
                    if job.get("contact_status") == "sent":
                        job["screening"]["decision"] = "sent"
                persist_analysis_jobs(jobs, config)
                write_json(config["artifact_paths"]["job_scan"], {"count": len(jobs), "jobs": jobs})
                STATE.jobs = jobs
                STATE.greetings_generated = STATE.greetings_approved = False
                return self.send_json({"count": len(jobs)})
        if path == "/api/scan":
            with STATE.lock:
                if STATE.scan_running:
                    return self.send_json({"started": False, "error": "扫描已在进行中，请稍等", "message": "扫描已在进行中"}, 409)
                if STATE.running:
                    return self.send_json({"started": False, "error": "投递任务运行中，暂不能扫描", "message": "投递任务运行中，暂不能扫描"}, 409)
            try:
                if os.environ.get("BOSS_AUTOPILOT_DEMO") != "1":
                    assert_boss_logged_in()
            except Exception as exc:
                payload, status = error_response(exc, 400, started=False)
                with STATE.lock:
                    STATE.last_error = payload["error"]
                return self.send_json(payload, status)
            with STATE.lock:
                STATE.stop_event.clear()
                STATE.scan_running = True
                STATE.last_error = ""

            def worker() -> None:
                try:
                    scan_jobs(should_stop=lambda: STATE.stop_event.is_set())
                except Exception as exc:
                    with STATE.lock:
                        STATE.last_error = explain_error(exc)["display"]
                finally:
                    with STATE.lock:
                        STATE.scan_running = False
                        STATE.stop_event.clear()

            threading.Thread(target=worker, daemon=True).start()
            return self.send_json({"started": True})
        if path == "/api/settings":
            try:
                posted = self.read_json()
                if not ENABLE_REAL_SEND:
                    posted["send_mode"] = "dry_run"
                saved = save_user_settings(posted)
                with STATE.lock:
                    STATE.greetings_generated = False
                    STATE.greetings_approved = False
                return self.send_json({"saved": True, "settings": saved, **public_settings_payload()})
            except Exception as exc:
                payload, status = error_response(exc, 400)
                return self.send_json(payload, status)
        if path == "/api/selection":
            payload = self.read_json()
            selected = selected_items([str(key) for key in payload.get("job_keys", [])])
            config = load_config()
            write_json(config["artifact_paths"]["selected_jobs"], {"count": len(selected), "items": selected})
            return self.send_json({"count": len(selected), "items": selected})
        if path == "/api/greetings/generate":
            try:
                items = generate_selected_greetings()
                return self.send_json({"generated": True, "approved": False, "items": items})
            except ValueError as exc:
                payload, status = error_response(exc, 400)
                return self.send_json(payload, status)
        if path == "/api/greetings/update":
            payload = self.read_json()
            try:
                items = update_selected_greetings(list(payload.get("items") or []))
                return self.send_json({"generated": True, "approved": False, "items": items})
            except ValueError as exc:
                payload, status = error_response(exc, 400)
                return self.send_json(payload, status)
        if path == "/api/greetings/approve":
            try:
                items = approve_selected_greetings()
                return self.send_json({"generated": True, "approved": True, "items": items})
            except ValueError as exc:
                payload, status = error_response(exc, 400)
                return self.send_json(payload, status)
        if path == "/api/apply":
            with STATE.lock:
                if STATE.scan_running:
                    return self.send_json({"error": "请等岗位获取结束后再投递"}, 409)
                if STATE.running:
                    payload, status = error_response("当前已有投递任务在运行", 409)
                    return self.send_json(payload, status)
                if not STATE.selected:
                    payload, status = error_response("请先勾选岗位", 400)
                    return self.send_json(payload, status)
                if not STATE.greetings_generated:
                    payload, status = error_response("请先生成打招呼用语", 400)
                    return self.send_json(payload, status)
                if not STATE.greetings_approved:
                    payload, status = error_response("请先检查并确认全部打招呼用语", 400)
                    return self.send_json(payload, status)
                config = load_config()
                state = StateStore(config["state_path"])
                batch_limit = min(
                    clamp_limit(config.get("send_limit_per_batch", 5), HARD_MAX_SEND_PER_RUN),
                    clamp_limit(config.get("max_jobs_per_run", 5), HARD_MAX_SEND_PER_RUN),
                    state.remaining_today(clamp_limit(config.get("daily_send_limit", 20), HARD_DAILY_SEND_LIMIT)),
                )
                if len(STATE.selected) > batch_limit:
                    payload, status = error_response(f"本批最多投递 {batch_limit} 个岗位，请减少勾选数量", 400)
                    return self.send_json(payload, status)
                STATE.run_log = []
                STATE.last_error = ""
                STATE.running = True
                STATE.stop_event.clear()
            threading.Thread(target=apply_selected, daemon=True).start()
            return self.send_json({"started": True})
        if path == "/api/stop":
            STATE.stop_event.set()
            return self.send_json({"stopping": True})
        self.send_error(404)


def serve(port: int = PORT, demo: bool = False) -> None:
    if demo:
        os.environ["BOSS_AUTOPILOT_DEMO"] = "1"
        demo_dir = tempfile.mkdtemp(prefix="boss-autopilot-demo-")
        os.environ["BOSS_AUTOPILOT_DEMO_DIR"] = demo_dir
        os.environ["BOSS_AUTOPILOT_USER_DIR"] = str(Path(demo_dir) / "user")
        with STATE.lock:
            STATE.jobs = json.loads((Path(__file__).resolve().parent / "demo_data" / "demo_jobs.json").read_text(encoding="utf-8"))
    server = ThreadingHTTPServer((HOST, port), Handler)
    print(f"网页控制台：http://{HOST}:{port}")
    if demo:
        print("演示模式（虚构数据，不会发送）")
    print("保持此窗口运行；按 Ctrl+C 停止控制台。")
    server.serve_forever()


if __name__ == "__main__":
    serve()
