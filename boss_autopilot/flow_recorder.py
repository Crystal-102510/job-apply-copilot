from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .boss import BossAutopilot
from .browser import connect_to_page, connect_to_zhipin, list_pages
from .storage import write_json


STORAGE_KEY = "boss_autopilot_manual_flow_v1"


RECORDER_JS = r"""
(() => {
  if (window.__bossAutopilotFlowRecorderInstalled) return;
  window.__bossAutopilotFlowRecorderInstalled = true;

  const storageKey = 'boss_autopilot_manual_flow_v1';
  const cleanText = value => String(value || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  const actionText = value => {
    const text = cleanText(value);
    return /^(立即沟通|继续沟通|去沟通|开聊|发送|确定|取消|关闭|上传|选择图片)$/.test(text) ? text : '';
  };
  const safeUrl = value => {
    try {
      const url = new URL(value || location.href, location.href);
      return url.origin + url.pathname;
    } catch (err) {
      return '';
    }
  };
  const descriptor = el => {
    if (!el) return {};
    return {
      tag: el.tagName || '',
      id: String(el.id || '').slice(0, 100),
      className: String(el.className || '').slice(0, 200),
      text: actionText(el.innerText || el.getAttribute?.('aria-label') || el.value),
      role: el.getAttribute?.('role') || '',
      type: el.getAttribute?.('type') || '',
      name: el.getAttribute?.('name') || '',
      placeholder: cleanText(el.getAttribute?.('placeholder')),
      ariaLabel: cleanText(el.getAttribute?.('aria-label')),
      contenteditable: el.getAttribute?.('contenteditable') || '',
      ka: String(el.getAttribute?.('ka') || '').slice(0, 120),
      href: safeUrl(el.getAttribute?.('href') || ''),
      hasRedirectUrl: Boolean(el.getAttribute?.('redirect-url')),
    };
  };
  const push = (kind, el, extra = {}) => {
    let events = [];
    try { events = JSON.parse(localStorage.getItem(storageKey) || '[]'); } catch (err) {}
    events.push({
      recordedAt: new Date().toISOString(),
      kind,
      url: safeUrl(location.href),
      title: document.title,
      element: descriptor(el),
      ...extra,
    });
    localStorage.setItem(storageKey, JSON.stringify(events.slice(-500)));
  };

  const editorSelector = 'textarea,[contenteditable="true"],[role="textbox"]';
  const inputStarted = new WeakSet();

  document.addEventListener('click', event => {
    const target = event.target?.closest?.('button,a,[role="button"],textarea,input,[contenteditable="true"]') || event.target;
    push('click', target);
  }, true);
  document.addEventListener('focusin', event => {
    if (event.target?.matches?.(editorSelector)) push('editor_focus', event.target);
  }, true);
  document.addEventListener('input', event => {
    if (!event.target?.matches?.(editorSelector) || inputStarted.has(event.target)) return;
    inputStarted.add(event.target);
    push('editor_input_started', event.target);
  }, true);
  document.addEventListener('keydown', event => {
    if (event.key === 'Enter' && event.target?.matches?.(editorSelector)) {
      push('editor_enter', event.target);
    }
  }, true);
  window.addEventListener('beforeunload', () => push('navigation_start', document.body));
  push('recorder_ready', document.body);
})();
"""


SNAPSHOT_JS = r"""
(() => {
  const visible = el => {
    if (!el) return false;
    const style = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
  };
  const clean = value => String(value || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  const actionText = value => {
    const text = clean(value);
    return /^(立即沟通|继续沟通|去沟通|开聊|发送|确定|取消|关闭|上传|选择图片)$/.test(text) ? text : '';
  };
  const safeUrl = value => {
    try { const url = new URL(value || location.href, location.href); return url.origin + url.pathname; }
    catch (err) { return ''; }
  };
  const describe = el => ({
    tag: el.tagName || '',
    id: String(el.id || '').slice(0, 100),
    className: String(el.className || '').slice(0, 200),
    role: el.getAttribute?.('role') || '',
    type: el.getAttribute?.('type') || '',
    name: el.getAttribute?.('name') || '',
    placeholder: clean(el.getAttribute?.('placeholder')),
    ariaLabel: clean(el.getAttribute?.('aria-label')),
    contenteditable: el.getAttribute?.('contenteditable') || '',
    ka: String(el.getAttribute?.('ka') || '').slice(0, 120),
  });
  const editors = Array.from(document.querySelectorAll(
    'textarea,[contenteditable="true"],[role="textbox"]'
  )).filter(visible).map(describe).slice(0, 20);
  const contactActions = Array.from(document.querySelectorAll(
    'button,a,[role="button"],a.btn-startchat,a[redirect-url]'
  )).filter(visible).map(el => ({ ...describe(el), text: actionText(el.innerText || el.value) }))
    .filter(item => /立即沟通|继续沟通|去沟通|开聊|发送/.test(item.text))
    .slice(0, 30);
  const dialogs = Array.from(document.querySelectorAll(
    '.dialog-wrap,.boss-dialog,[role="dialog"],[class*="dialog"],[class*="modal"],[class*="popup"],[class*="chat-box"]'
  )).filter(visible).map(el => ({
    tag: el.tagName || '',
    id: String(el.id || '').slice(0, 100),
    className: String(el.className || '').slice(0, 200),
    actions: Array.from(el.querySelectorAll('button,a,[role="button"]'))
      .filter(visible).map(node => actionText(node.innerText || node.value)).filter(Boolean).slice(0, 20),
  })).slice(0, 20);
  const chatContainers = Array.from(document.querySelectorAll(
    '[class*="chat"],[class*="message"],[class*="conversation"]'
  )).filter(visible).map(el => ({
    tag: el.tagName || '',
    id: String(el.id || '').slice(0, 100),
    className: String(el.className || '').slice(0, 200),
  })).slice(0, 30);
  return {
    url: safeUrl(location.href),
    title: document.title,
    readyState: document.readyState,
    editors,
    contactActions,
    dialogs,
    chatContainers,
  };
})()
"""


def _drain_events(bot: BossAutopilot) -> list[dict[str, Any]]:
    raw = bot.evaluate(
        f"""
        (() => {{
          const key = {json.dumps(STORAGE_KEY)};
          let events = [];
          try {{ events = JSON.parse(localStorage.getItem(key) || '[]'); }} catch (err) {{}}
          localStorage.setItem(key, '[]');
          return events;
        }})()
        """
    )
    return raw if isinstance(raw, list) else []


def _wait_until_recordable(bot: BossAutopilot, timeout: float = 20.0) -> None:
    """等待 BOSS 页面真正可记录。

    Chrome 在跳转过程中可能短暂暴露 about:blank 或受限制文档，
    此时读取 localStorage 会抛 SecurityError。必须等到真正的
    zhipin.com 文档加载完成后再安装录制器。
    """
    deadline = time.time() + timeout
    last_url = ""
    while time.time() < deadline:
        try:
            status = bot.evaluate(
                r"""
                (() => {
                  const url = location.href;
                  if (!/^https:\/\/([^.]+\.)?zhipin\.com\//.test(url)) {
                    return { ready: false, url };
                  }
                  const key = '__boss_autopilot_storage_probe__';
                  localStorage.setItem(key, '1');
                  localStorage.removeItem(key);
                  return { ready: true, url };
                })()
                """,
                timeout=3.0,
            ) or {}
            last_url = str(status.get("url") or last_url)
            if status.get("ready"):
                return
        except Exception:
            pass
        time.sleep(0.25)
    detail = f" 当前 URL：{last_url}" if last_url else ""
    raise RuntimeError(f"录制器等待 BOSS 页面可用超时。{detail}")


def _install_recorder(bot: BossAutopilot, clear_existing: bool = False) -> None:
    _wait_until_recordable(bot)
    bot.client.call("Page.addScriptToEvaluateOnNewDocument", {"source": RECORDER_JS})
    if clear_existing:
        bot.evaluate(f"localStorage.setItem({json.dumps(STORAGE_KEY)}, '[]')")
    bot.evaluate(RECORDER_JS)


def _reconnect_bot(bot: BossAutopilot) -> BossAutopilot:
    """页面跳转或关闭时，跟随到当前最新的 BOSS 页面。"""
    config = bot.config
    try:
        pages = [
            page for page in list_pages(config)
            if "zhipin.com" in str(page.get("url") or "")
        ]
    except Exception:
        pages = []
    if pages:
        client = connect_to_page(pages[0], config)
    else:
        client = connect_to_zhipin(config)
    return BossAutopilot(client, config, bot.state)


def record_manual_flow(
    bot: BossAutopilot,
    output_path: str | Path,
    poll_interval: float = 0.4,
) -> None:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    started_at = datetime.now().astimezone().isoformat()
    recording: dict[str, Any] = {
        "version": 1,
        "started_at": started_at,
        "finished_at": "",
        "privacy": "No input values or URL query parameters are recorded.",
        "events": [],
    }

    _wait_until_recordable(bot)
    _install_recorder(bot, clear_existing=True)

    last_snapshot = ""
    consecutive_errors = 0
    reconnected_clients = []
    print(f"[RECORDING] 已开始：{output}", flush=True)
    print("请在独立 Chrome 中手动完成一次投递；完成后回到这里按 Ctrl+C 停止并保存。", flush=True)

    try:
        while True:
            try:
                bot.evaluate(RECORDER_JS, timeout=3.0)
                recording["events"].extend(_drain_events(bot))
                snapshot = bot.evaluate(SNAPSHOT_JS, timeout=3.0)
                snapshot_key = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
                if snapshot_key != last_snapshot:
                    recording["events"].append(
                        {
                            "recordedAt": datetime.now().astimezone().isoformat(),
                            "kind": "page_snapshot",
                            "snapshot": snapshot,
                        }
                    )
                    last_snapshot = snapshot_key
                write_json(output, recording)
                consecutive_errors = 0
            except Exception as exc:
                consecutive_errors += 1
                if consecutive_errors == 1:
                    recording["events"].append(
                        {
                            "recordedAt": datetime.now().astimezone().isoformat(),
                            "kind": "connection_lost",
                            "errorType": type(exc).__name__,
                        }
                    )
                try:
                    replacement = _reconnect_bot(bot)
                    _install_recorder(replacement, clear_existing=False)
                    reconnected_clients.append(replacement.client)
                    bot = replacement
                    consecutive_errors = 0
                    last_snapshot = ""
                    recording["events"].append(
                        {
                            "recordedAt": datetime.now().astimezone().isoformat(),
                            "kind": "connection_restored",
                            "url": str(bot.evaluate("location.origin + location.pathname") or ""),
                        }
                    )
                    print("[RECORDING] 页面已切换，录制器已自动跟随。", flush=True)
                except Exception:
                    pass
            time.sleep(poll_interval)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            recording["events"].extend(_drain_events(bot))
        except Exception:
            pass
        recording["finished_at"] = datetime.now().astimezone().isoformat()
        write_json(output, recording)
        for client in reconnected_clients:
            try:
                client.close()
            except Exception:
                pass
        print(f"[SAVED] 已保存 {len(recording['events'])} 条结构记录：{output}", flush=True)
