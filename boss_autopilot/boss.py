from __future__ import annotations

import hashlib
import json
import random
import re
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin

from .cdp import CDPClient, CDPError
from .materials import enabled_step_names, text_materials
from .rules import BOSS_DIGIT_TRANSLATION, generate_greeting
from .state import StateStore
from .safety import ENABLE_REAL_SEND, HARD_DAILY_SEND_LIMIT, HARD_MAX_SEND_PER_RUN, clamp_delay, clamp_limit


VISIBLE_JS = """
function isVisible(el) {
  if (!el) return false;
  const style = window.getComputedStyle(el);
  const rect = el.getBoundingClientRect();
  return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
}
"""

LOGIN_REQUIRED_TERMS = [
    "登录查看完整内容",
    "登录后查看完整内容",
    "登录后查看更多",
    "请先登录",
    "立即登录",
    "扫码登录",
    "密码登录",
    "验证码登录",
    "手机号登录",
    "登录/注册",
    "注册/登录",
]


def page_requires_login(text: str, url: str = "") -> bool:
    normalized = re.sub(r"\s+", "", str(text or ""))
    current_url = str(url or "").lower()
    return "login.zhipin.com" in current_url or any(term in normalized for term in LOGIN_REQUIRED_TERMS)


class BossAutopilot:
    def __init__(self, client: CDPClient, config: dict[str, Any], state: StateStore):
        self.client = client
        self.config = config
        self.state = state

    def evaluate(self, expression: str, timeout: float | None = None) -> Any:
        result = self.client.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
            },
            timeout=timeout or float(self.config.get("page_timeout", 30.0)),
        )
        if "exceptionDetails" in result:
            raise CDPError(f"Runtime exception: {result['exceptionDetails']}")
        return result.get("result", {}).get("value")

    def status(self) -> dict[str, Any]:
        selectors = self.config["selector_hints"]["job_cards"]
        selector_js = repr(",".join(selectors))
        return self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const cards = Array.from(document.querySelectorAll({selector_js})).filter(isVisible);
              const bodyText = document.body ? document.body.innerText : "";
              return {{
                url: location.href,
                title: document.title,
                card_count: cards.length,
                login_hint: /登录|扫码|注册/.test(bodyText),
                stop_hint: /验证码|行为验证|安全验证|拖动滑块|访问过于频繁/.test(bodyText),
              }};
            }})()
            """
        )

    def login_status(self) -> dict[str, Any]:
        status = self.evaluate(
            """
            (() => {
              const text = (document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').trim();
              return {
                url: location.href,
                title: document.title,
                body_text: text,
                text_sample: text.slice(0, 500),
              };
            })()
            """
        ) or {}
        text = str(status.get("body_text") or "")
        url = str(status.get("url") or "")
        matched_terms = [term for term in LOGIN_REQUIRED_TERMS if term in re.sub(r"\s+", "", text)]
        status["login_required"] = page_requires_login(text, url)
        status["matched_terms"] = matched_terms
        status.pop("body_text", None)
        return status

    def assert_logged_in(self) -> None:
        status = self.login_status()
        if status.get("login_required"):
            term_text = "、".join(status.get("matched_terms") or []) or "登录页"
            raise RuntimeError(
                "请先在 Chrome 里登录 BOSS 直聘，再点击扫描岗位。"
                f" 当前页面检测到：{term_text}。"
            )

    def probe(self) -> dict[str, Any]:
        return self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const textOf = el => (el.innerText || el.value || el.getAttribute('aria-label') || el.title || '').trim();
              const buttons = Array.from(document.querySelectorAll('button,a,[role="button"],.btn,[class*="btn"]'))
                .filter(isVisible).slice(0, 80).map(el => textOf(el)).filter(Boolean);
              const inputs = Array.from(document.querySelectorAll('textarea,[contenteditable="true"],input[type="text"]'))
                .filter(isVisible).map(el => el.tagName.toLowerCase() + (el.getAttribute('contenteditable') ? '[contenteditable]' : ''));
              const fileInputs = Array.from(document.querySelectorAll('input[type="file"]')).length;
              return {{
                status: {{
                  url: location.href,
                  title: document.title,
                }},
                cards: Array.from(document.querySelectorAll('.job-card-wrap,.job-card-box,[class*="job-card"]')).filter(isVisible).length,
                visible_buttons: buttons,
                visible_inputs: inputs,
                file_inputs: fileInputs,
              }};
            }})()
            """
        )

    def scan_page_diagnostics(self, sample_limit: int = 8) -> dict[str, Any]:
        scopes = self.config["selector_hints"]["detail_scopes"]
        cards = self.config["selector_hints"]["job_cards"]
        return self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const detailScopes = {scopes!r};
              const cardSelectors = {cards!r};
              const normalize = value => (value || '').replace(/\\s+/g, ' ').trim();
              const bodyText = normalize(document.body ? document.body.innerText : '');
              const cards = [];
              for (const sel of cardSelectors) {{
                let nodes = [];
                try {{ nodes = Array.from(document.querySelectorAll(sel)).filter(isVisible); }} catch (err) {{ nodes = []; }}
                for (const el of nodes) {{
                  if (cards.length >= {int(sample_limit)}) break;
                  cards.push({{
                    selector: sel,
                    className: String(el.className || ''),
                    href: el.querySelector('a[href]')?.href || '',
                    text_length: normalize(el.innerText).length,
                  }});
                }}
                if (cards.length >= {int(sample_limit)}) break;
              }}
              const details = [];
              for (const sel of detailScopes) {{
                if (sel === 'body') continue;
                let nodes = [];
                try {{ nodes = Array.from(document.querySelectorAll(sel)).filter(isVisible); }} catch (err) {{ nodes = []; }}
                for (const el of nodes.slice(0, 3)) {{
                  details.push({{
                    selector: sel,
                    className: String(el.className || ''),
                    textLength: normalize(el.innerText).length,
                    text_length: normalize(el.innerText).length,
                  }});
                }}
              }}
              return {{
                url: location.href,
                title: document.title,
                readyState: document.readyState,
                login_hint: /登录|扫码|注册/.test(bodyText),
                stop_hint: /验证码|行为验证|安全验证|拖动滑块|访问过于频繁/.test(bodyText),
                cards,
                card_count_sampled: cards.length,
                detail_candidates: details,
              }};
            }})()
            """
        ) or {}

    def detect_stop_marker(self) -> str | None:
        markers = self.config.get("stop_text_markers", [])
        marker_js = repr(markers)
        return self.evaluate(
            f"""
            (() => {{
              const markers = {marker_js};
              const text = document.body ? document.body.innerText : "";
              return markers.find(marker => text.includes(marker)) || null;
            }})()
            """
        )

    def list_cards(self) -> list[dict[str, Any]]:
        selector = ",".join(self.config["selector_hints"]["job_cards"])
        cards = self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const seen = new Set();
              const cards = Array.from(document.querySelectorAll({selector!r})).filter(isVisible);
              const out = [];
              for (const [index, card] of cards.entries()) {{
                const text = (card.innerText || '').replace(/\\s+/g, ' ').trim();
                const link = card.querySelector('a[href*="/job_detail/"]')?.href || card.querySelector('a[href]')?.href || '';
                if (link && !link.includes('/job_detail/')) continue;
                if (!link && !/(产品|AI|AIGC|Agent|运营|实习|经理|元\\/天|天\\/周)/i.test(text)) continue;
                const dedupeKey = link || text.slice(0, 100);
                if (seen.has(dedupeKey)) continue;
                seen.add(dedupeKey);
                const id = card.getAttribute('data-jobid') || card.getAttribute('data-id') || link || text.slice(0, 100);
                out.push({{ index, id, link, text }});
              }}
              return out;
            }})()
            """
        )
        for card in cards:
            card["job_key"] = stable_job_key(card)
            # canon_id 是链接里的加密岗位 ID，跨扫描稳定，用来做去重和"是否看过"判断
            card["canon_id"] = canonical_job_id(str(card.get("link", "")))
        return cards

    def wait_for_cards(self, timeout: float | None = None) -> list[dict[str, Any]]:
        deadline = time.time() + (timeout or float(self.config.get("element_timeout", 5.0)))
        last_cards: list[dict[str, Any]] = []
        while time.time() < deadline:
            last_cards = self.list_cards()
            if last_cards:
                return last_cards
            time.sleep(0.5)
        return last_cards

    def wait_ready(self, timeout: float | None = None) -> None:
        deadline = time.time() + (timeout or float(self.config.get("page_timeout", 30.0)))
        while time.time() < deadline:
            try:
                state = self.evaluate("document.readyState", timeout=3.0)
                body_len = self.evaluate("document.body ? document.body.innerText.length : 0", timeout=3.0) or 0
                if state in {"interactive", "complete"} and body_len > 30:
                    return
            except Exception:
                pass
            time.sleep(0.5)

    def navigate(self, url: str) -> None:
        self.client.call("Page.navigate", {"url": url})
        self.wait_ready()

    def reload_page(self) -> None:
        self.client.call("Page.reload", {"ignoreCache": True})
        self.wait_ready()

    def select_latest_sort(self) -> bool:
        return bool(self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const nodes = Array.from(document.querySelectorAll('button,a,[role="button"],div,span'))
                .filter(isVisible);
              for (const node of nodes) {{
                const text = (node.innerText || node.getAttribute('aria-label') || '').replace(/\\s+/g, '').trim();
                if (text === '最新发布' || text === '最新') {{
                  const clickable = node.closest('button,a,[role="button"]') || node;
                  clickable.click();
                  return true;
                }}
              }}
              return false;
            }})()
            """
        ))

    def click_card(self, index: int, title: str = "") -> None:
        selector = ",".join(self.config["selector_hints"]["job_cards"])
        old_snapshot = self.current_detail_text(limit=240)
        ok = self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const cards = Array.from(document.querySelectorAll({selector!r})).filter(isVisible);
              const card = cards[{index}];
              if (!card) return false;
              card.scrollIntoView({{ block: 'center', inline: 'nearest' }});
              card.dispatchEvent(new MouseEvent('mouseover', {{ bubbles: true }}));
              const link = card.querySelector('a[href]');
              if (link) link.click(); else card.click();
              return true;
            }})()
            """
        )
        if not ok:
            raise RuntimeError(f"未找到第 {index} 个职位卡片。")
        deadline = time.time() + float(self.config.get("element_timeout", 5.0))
        while time.time() < deadline:
            new_snapshot = self.current_detail_text(limit=240)
            if new_snapshot and new_snapshot != old_snapshot:
                return
            if title and title in new_snapshot:
                return
            time.sleep(0.3)

    def click_card_by_key(self, job_key: str, title: str = "") -> bool:
        """Click a card by a stable fingerprint, avoiding stale indexes."""
        old_snapshot = self.current_detail_text(limit=240)
        cards = self.list_cards()
        target = None
        for card in cards:
            if stable_job_key(card) == job_key:
                target = card
                break
        if target is None:
            return False

        selector = ",".join(self.config["selector_hints"]["job_cards"])
        target_json = json.dumps(
            {
                "id": target.get("id", ""),
                "link": target.get("link", ""),
                "text": target.get("text", ""),
            },
            ensure_ascii=False,
        )
        clicked = self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const target = {target_json};
              const normalize = value => (value || '').replace(/\\s+/g, ' ').trim();
              const targetText = normalize(target.text);
              const targetPrefix = targetText.slice(0, 120);
              const cards = Array.from(document.querySelectorAll({selector!r})).filter(isVisible);
              let match = null;
              let matchIndex = -1;
              for (let index = 0; index < cards.length; index++) {{
                const card = cards[index];
                const text = (card.innerText || '').replace(/\\s+/g, ' ').trim();
                const link = card.querySelector('a[href*="/job_detail/"]')?.href || card.querySelector('a[href]')?.href || '';
                const id = card.getAttribute('data-jobid') || card.getAttribute('data-id') || link || text.slice(0, 100);
                if ((target.link && link === target.link)
                  || (target.id && id === target.id)
                  || (targetPrefix && text.startsWith(targetPrefix))) {{
                  match = card;
                  matchIndex = index;
                  break;
                }}
              }}
              if (!match) return {{ ok: false }};
              match.scrollIntoView({{ block: 'center', inline: 'nearest' }});
              match.dispatchEvent(new MouseEvent('mouseover', {{ bubbles: true }}));
              const link = match.querySelector('a[href*="/job_detail/"]') || match.querySelector('a[href]');
              const clickable = link || match;
              clickable.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true }}));
              clickable.dispatchEvent(new MouseEvent('mouseup', {{ bubbles: true }}));
              clickable.click();
              return {{ ok: true, index: matchIndex, text: normalize(match.innerText).slice(0, 160) }};
            }})()
            """
        ) or {}
        if not clicked.get("ok"):
            return False
        deadline = time.time() + float(self.config.get("element_timeout", 5.0))
        while time.time() < deadline:
            new_snapshot = self.current_detail_text(limit=240)
            if new_snapshot and new_snapshot != old_snapshot:
                return True
            if title and title in new_snapshot:
                return True
            time.sleep(0.3)
        return True

    def current_detail_text(self, limit: int = 4000) -> str:
        scopes = self.config["selector_hints"]["detail_scopes"]
        scope_js = repr(scopes)
        return self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const scopes = {scope_js}.filter(sel => sel !== 'body');
              const headings = /(职位详情|岗位职责|工作职责|工作内容|职位描述|岗位描述|任职要求|岗位要求|职位要求|加分项)/;
              let best = null;
              const consider = (el, selector) => {{
                if (!el || !isVisible(el)) return;
                const text = (el.innerText || '').replace(/\\s+/g, ' ').trim();
                if (text.length < 40) return;
                let score = Math.min(text.length, 3000);
                if (headings.test(text)) score += 5000;
                if (/立即沟通|继续沟通|职位发布者/.test(text)) score += 300;
                if (/推荐职位|相似职位|看过该职位的人/.test(text)) score -= 1000;
                if (!best || score > best.score) best = {{ el, text, selector, score }};
              }};
              for (const sel of scopes) {{
                let nodes = [];
                try {{ nodes = Array.from(document.querySelectorAll(sel)); }} catch (err) {{ nodes = []; }}
                for (const el of nodes) consider(el, sel);
              }}
              return best ? best.text.slice(0, {int(limit)}) : '';
            }})()
            """
        ) or ""

    def extract_current_job_detail(self, card: dict[str, Any] | None = None) -> dict[str, Any]:
        card = card or {}
        scopes = self.config["selector_hints"]["detail_scopes"]
        scope_js = repr(scopes)
        detail = self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const scopes = {scope_js}.filter(sel => sel !== 'body');
              const headings = /(职位详情|岗位职责|工作职责|工作内容|职位描述|岗位描述|任职要求|岗位要求|职位要求|加分项)/;
              let panel = null;
              let panelText = '';
              let panelSelector = '';
              let panelScore = 0;
              const consider = (el, selector) => {{
                if (!el || !isVisible(el)) return;
                const text = (el.innerText || '').replace(/\\s+/g, ' ').trim();
                if (text.length < 40) return;
                let score = Math.min(text.length, 3000);
                if (headings.test(text)) score += 5000;
                if (/立即沟通|继续沟通|职位发布者/.test(text)) score += 300;
                if (/推荐职位|相似职位|看过该职位的人/.test(text)) score -= 1000;
                if (score > panelScore) {{
                  panel = el;
                  panelText = text;
                  panelSelector = selector;
                  panelScore = score;
                }}
              }};
              for (const sel of scopes) {{
                let nodes = [];
                try {{ nodes = Array.from(document.querySelectorAll(sel)); }} catch (err) {{ nodes = []; }}
                for (const el of nodes) consider(el, sel);
              }}
              if (!panel && /\\/job_detail\\//.test(location.href) && document.body) {{
                panel = document.body;
                panelText = (panel.innerText || '').replace(/\\s+/g, ' ').trim();
                panelSelector = 'body:job_detail_fallback';
                panelScore = Math.min(panelText.length, 3000);
              }}
              const text = panelText;
              const titleNode = panel ? panel.querySelector('.job-title, .job-name, [class*="job-title"], [class*="job-name"], h1, h2') : null;
              const companyNode = panel ? panel.querySelector('.company-name, [class*="company-name"], [class*="company"] a, [class*="company"]') : null;
              const salaryNode = panel ? panel.querySelector('.salary, [class*="salary"], [class*="red"]') : null;
              return {{
                detail_text: text,
                title_guess: titleNode ? titleNode.innerText.trim() : '',
                company_guess: companyNode ? companyNode.innerText.trim() : '',
                salary_guess: salaryNode ? salaryNode.innerText.trim() : '',
                detail_selector: panelSelector,
                detail_score: panelScore,
                page_url: location.href,
              }};
            }})()
            """
        ) or {}
        card_text = str(card.get("text", ""))
        return {
            "job_key": card.get("job_key", ""),
            "index": card.get("index"),
            "link": card.get("link", ""),
            "card_text": card_text,
            "title": guess_title(card_text) or clean_guess(detail.get("title_guess")),
            "company": guess_company(card_text) or clean_guess(detail.get("company_guess")),
            "salary": clean_guess(detail.get("salary_guess")),
            "detail_text": detail.get("detail_text", ""),
            "detail_selector": detail.get("detail_selector", ""),
            "detail_score": detail.get("detail_score", 0),
            "page_url": detail.get("page_url", ""),
        }

    def _chat_input_visible(self) -> bool:
        """检查页面上是否已经出现可见的聊天输入框。

        注意：JS 里必须带上 isVisible 的函数定义（VISIBLE_JS），
        以前这里漏掉了导致检查永远报错、静默失效。
        """
        input_selector = ",".join(self.config["selector_hints"]["chat_inputs"])
        try:
            return bool(self.evaluate(
                f"""
                (() => {{
                  {VISIBLE_JS}
                  return Array.from(document.querySelectorAll({input_selector!r})).some(el => isVisible(el));
                }})()
                """
            ))
        except Exception:
            return False

    def _chat_input_matches(self, item: dict[str, Any]) -> bool:
        """确认可见输入框属于目标公司/岗位的对话面板。

        消息页可能保留上一个联系人的输入框；只判断“有输入框”
        存在发错人的风险。这里从输入框向上查找对话主面板，
        要求其中包含目标公司名（没有公司名时才用岗位名）。
        """
        company = str(item.get("company") or "").strip()
        title = str(item.get("title") or "").strip()
        expected = company or title
        if not expected:
            return False
        input_selector = ",".join(self.config["selector_hints"]["chat_inputs"])
        expected_js = json.dumps(expected, ensure_ascii=False)
        try:
            return bool(self.evaluate(
                f"""
                (() => {{
                  {VISIBLE_JS}
                  const expected = {expected_js}.replace(/\\s+/g, '');
                  const inputs = Array.from(document.querySelectorAll({input_selector!r})).filter(isVisible);
                  for (const input of inputs) {{
                    let node = input;
                    for (let depth = 0; node && depth < 9; depth++, node = node.parentElement) {{
                      if (node === document.body || node === document.documentElement) break;
                      const text = (node.innerText || '').replace(/\\s+/g, '');
                      if (text.includes(expected)) return true;
                    }}
                  }}
                  return false;
                }})()
                """
            ))
        except Exception:
            return False

    def _contact_redirect_url(self) -> str:
        """读取沟通按钮自带的 redirect-url（BOSS 把聊天页地址存在这个属性里）。"""
        try:
            return str(self.evaluate(
                f"""
                (() => {{
                  {VISIBLE_JS}
                  const nodes = Array.from(document.querySelectorAll('a.btn-startchat[redirect-url], a[redirect-url]')).filter(isVisible);
                  const target = nodes.find(node => /立即沟通|继续沟通|开聊/.test((node.innerText || '').trim())) || nodes[0];
                  return target ? (target.getAttribute('redirect-url') || '') : '';
                }})()
                """
            ) or "")
        except Exception:
            return ""

    def _click_contact_button(self, words: list[str]) -> bool:
        """按文字点击详情页上的沟通按钮（立即沟通/继续沟通/开聊）。"""
        scopes = self.config["selector_hints"]["detail_scopes"]
        words_js = json.dumps(words, ensure_ascii=False)
        return bool(self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const words = {words_js};
              const matches = node => {{
                const text = (node.innerText || node.value || node.getAttribute('aria-label') || node.title || '').trim();
                return words.some(word => text.includes(word));
              }};
              const fire = node => {{
                node.scrollIntoView({{ block: 'center', inline: 'nearest' }});
                node.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true }}));
                node.dispatchEvent(new MouseEvent('mouseup', {{ bubbles: true }}));
                node.click();
              }};
              // 先找 BOSS 标准的沟通按钮（a.btn-startchat 带 redirect-url 属性）
              const exact = Array.from(document.querySelectorAll(
                'a.btn-startchat, a[ka*="go_chat"], a[redirect-url]'
              )).filter(isVisible).filter(matches);
              if (exact.length) {{ fire(exact[0]); return true; }}
              // 兜底：在岗位详情区域里按文字模糊找
              const scopeNodes = {scopes!r}.map(sel => document.querySelector(sel)).filter(Boolean);
              scopeNodes.push(document.body);
              for (const scope of scopeNodes) {{
                if (!scope) continue;
                const nodes = Array.from(scope.querySelectorAll('button,a,[role="button"],.btn,[class*="btn"]')).filter(isVisible).filter(matches);
                if (nodes.length) {{
                  fire(nodes[0].closest('a,button,[role="button"]') || nodes[0]);
                  return true;
                }}
              }}
              return false;
            }})()
            """
        ))

    def _handle_startchat_dialog(self) -> str:
        """处理点击「立即沟通」后弹出的小弹窗。

        BOSS 网页版点「立即沟通」不会直接跳聊天页，而是先弹一个小窗
        （有的带输入框，有的只有「去沟通/继续沟通」按钮）。
        返回值：
          'confirmed' —— 弹窗里找到并点了「去沟通」类按钮（会跳聊天页）
          'closed'    —— 弹窗里没有确认按钮，只好把它关掉（之后再点「继续沟通」）
          'none'      —— 没检测到弹窗
        """
        return str(self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const dialogs = Array.from(document.querySelectorAll(
                '.dialog-wrap, .boss-dialog, [class*="dialog"], [class*="modal"], [class*="popup"], [class*="chat-box"]'
              )).filter(isVisible);
              if (!dialogs.length) return 'none';
              // 只点会跳转到聊天页的按钮；不点「发送/确定」，
              // 避免误把 BOSS 默认打招呼语发出去
              const confirmWords = ['去沟通', '继续沟通'];
              for (const dialog of dialogs) {{
                const nodes = Array.from(dialog.querySelectorAll('button,a,[role="button"],.btn,[class*="btn"]')).filter(isVisible);
                for (const node of nodes) {{
                  const text = (node.innerText || node.value || '').trim();
                  if (confirmWords.some(word => text === word || text.includes(word))) {{
                    node.click();
                    return 'confirmed';
                  }}
                }}
              }}
              // 没有确认按钮：找关闭按钮把弹窗关掉
              const closeWords = ['留在此页', '取消', '关闭'];
              for (const dialog of dialogs) {{
                const nodes = Array.from(dialog.querySelectorAll(
                  'button,a,[role="button"],.btn,[class*="btn"],[class*="close"],.icon-close'
                )).filter(isVisible);
                for (const node of nodes) {{
                  const text = (node.innerText || node.value || '').trim();
                  const isCloseIcon = /close/i.test(node.className || '');
                  if (isCloseIcon || closeWords.some(word => text === word || text.includes(word))) {{
                    node.click();
                    return 'closed';
                  }}
                }}
              }}
              return 'none';
            }})()
            """
        ) or "none")

    def _wait_chat_input(self, timeout: float) -> bool:
        """在限定时间内轮询等待聊天输入框出现。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._chat_input_visible():
                return True
            time.sleep(0.25)
        return False

    def _select_chat_history_item(self, item: dict[str, Any], timeout: float = 3.0) -> bool:
        """在消息页左侧按公司名选择会话，并确认输入框出现。

        BOSS 有时只让消息页短暂可用，随后自动返回来源页。必须在联系人
        列表渲染出来后立即选择目标会话，不能只等待页面自己稳定。
        """
        company = str(item.get("company") or "").strip()
        if not company:
            return False
        company_js = json.dumps(company, ensure_ascii=False)
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                clicked = bool(self.evaluate(
                    f"""
                    (() => {{
                      {VISIBLE_JS}
                      const company = {company_js}.replace(/\\s+/g, '');
                      const nodes = Array.from(document.querySelectorAll('body *'))
                        .filter(isVisible)
                        .filter(node => (node.innerText || '').replace(/\\s+/g, '').includes(company))
                        .sort((a, b) => (a.innerText || '').length - (b.innerText || '').length);
                      const node = nodes[0];
                      if (!node) return false;
                      const row = node.closest('li,[class*="friend-item"],[class*="contact-item"]') || node;
                      row.scrollIntoView({{ block: 'center', inline: 'nearest' }});
                      row.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true }}));
                      row.dispatchEvent(new MouseEvent('mouseup', {{ bubbles: true }}));
                      row.click();
                      return true;
                    }})()
                    """,
                    timeout=2.0,
                ))
                wait_time = min(1.2, max(0.2, deadline - time.time()))
                if clicked and self._wait_chat_input(wait_time) and self._chat_input_matches(item):
                    return True
            except Exception:
                pass
            time.sleep(0.1)
        return False

    def recover_chat_input(self, item: dict[str, Any], timeout: float = 5.0) -> bool:
        """恢复某个岗位的聊天输入框，不发送任何内容。

        优先从消息页联系人列表重新选择目标公司；失败时再回到岗位详情，
        重新走一次“立即沟通/继续沟通”。每份材料发送前都可调用一次，
        因此即使页面在两条消息之间跳回详情页，也只会补发缺失项。
        """
        if self._chat_input_matches(item):
            return True

        history_url = str(self.config.get("history_url") or "https://www.zhipin.com/web/geek/chat")
        try:
            self.navigate(history_url)
            if self._select_chat_history_item(item, timeout=min(timeout, 3.0)):
                return True
        except Exception:
            pass

        url = str(item.get("url") or item.get("link") or "").strip()
        if not url:
            return False
        try:
            self.navigate(url)
            expected_id = canonical_job_id(url)
            current_id = canonical_job_id(str(self.evaluate("location.href") or ""))
            if expected_id and current_id != expected_id:
                return False
            state = self.wait_contact_button()
            if state in {"missing", "stopped"}:
                return False
            return self.click_contact()
        except Exception:
            return False

    def click_contact(self) -> bool:
        if not ENABLE_REAL_SEND or self.config.get("dry_run", True):
            return False
        """建立沟通并确保进入聊天界面（v1.4 多阶段策略）。

        模拟人工成功路径：
        1. 聊天输入框已经在了就直接返回。
        2. 如果按钮已是「继续沟通」，点一下就会跳聊天页。
        3. 如果是「立即沟通」：点击后 BOSS 会弹小弹窗而不是跳页面，
           所以先处理弹窗（有「去沟通」就点、没有就关掉），
           再点变成「继续沟通」的按钮进入聊天页。
        4. 还不行就直接跳转按钮自带的 redirect-url 聊天页地址兜底。
        """
        if self._chat_input_visible():
            return True

        chat_timeout = float(self.config.get("chat_input_timeout", 15.0))
        # 进入前先记住 redirect-url，页面跳转后就取不到了
        redirect_url = self._contact_redirect_url()
        button_state = self.contact_button_state()

        # ===== 阶段 1：按钮已是「继续沟通」，点击直接进聊天页 =====
        if button_state == "contacted":
            if self._click_contact_button(["继续沟通"]):
                if self._wait_chat_input(chat_timeout):
                    return True
            return self._open_chat_by_redirect(redirect_url, chat_timeout)

        # ===== 阶段 2：点「立即沟通」建立沟通关系 =====
        if not self._click_contact_button(["立即沟通", "开聊", "继续沟通"]):
            return False

        # 点击后短暂等待：可能直接出输入框（弹窗内嵌聊天），也可能弹小弹窗
        deadline = time.time() + 6.0
        dialog_result = "none"
        while time.time() < deadline:
            if self._chat_input_visible():
                return True
            dialog_result = self._handle_startchat_dialog()
            if dialog_result != "none":
                break
            time.sleep(0.4)

        if dialog_result == "confirmed":
            # 弹窗里点了「去沟通」，等聊天页加载
            if self._wait_chat_input(chat_timeout):
                return True

        # ===== 阶段 3：弹窗已关闭（或没弹窗），按人工路径点「继续沟通」 =====
        time.sleep(0.8)
        for _ in range(2):
            # 可能还残留一层弹窗，先再关一次
            self._handle_startchat_dialog()
            if self._click_contact_button(["继续沟通"]):
                if self._wait_chat_input(chat_timeout):
                    return True
            time.sleep(0.8)

        # ===== 阶段 4：兜底——直接导航到按钮自带的聊天页地址 =====
        return self._open_chat_by_redirect(redirect_url, chat_timeout)

    def _open_chat_by_redirect(self, redirect_url: str, timeout: float) -> bool:
        """兜底方案：直接打开沟通按钮 redirect-url 指向的聊天页。"""
        if not redirect_url:
            redirect_url = self._contact_redirect_url()
        if not redirect_url:
            return False
        current = str(self.evaluate("location.href") or "https://www.zhipin.com/")
        # redirect-url 可能是相对路径（/web/geek/chat?id=...），拼成完整地址
        full_url = urljoin(current, redirect_url)
        try:
            self.navigate(full_url)
        except Exception:
            return False
        return self._wait_chat_input(timeout)

    def contact_button_state(self) -> str:
        """Return the visible BOSS action: new, contacted, or missing."""
        return str(self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const nodes = Array.from(document.querySelectorAll(
                'a.btn-startchat[redirect-url], a[ka*="go_chat"], a[redirect-url], button, [role="button"]'
              )).filter(isVisible);
              for (const node of nodes) {{
                const text = (node.innerText || node.value || node.getAttribute('aria-label') || '').replace(/\\s+/g, '').trim();
                if (text.includes('继续沟通')) return 'contacted';
                if (text.includes('立即沟通') || text.includes('开聊')) return 'new';
              }}
              return 'missing';
            }})()
            """
        ) or "missing")

    def wait_contact_button(self) -> str:
        """轮询等待“立即沟通/继续沟通”按钮出现。

        BOSS 详情页打开时会先经过一次 _security_check 中转跳转，
        按钮又是页面 JS 渲染出来的，所以刚加载完时经常还查不到按钮。
        这里每 0.5 秒查一次，最多等 contact_button_timeout 秒（默认 12 秒），
        期间如果出现验证码等风险提示就立即返回 'stopped'。
        """
        deadline = time.time() + float(self.config.get("contact_button_timeout", 12.0))
        state = "missing"
        while time.time() < deadline:
            try:
                if self.detect_stop_marker():
                    return "stopped"
                state = self.contact_button_state()
            except Exception:
                # 页面正在跳转时 JS 执行可能报错，忽略后继续重试
                state = "missing"
            if state != "missing":
                return state
            time.sleep(0.5)
        return state

    def focus_chat_input(self) -> bool:
        selectors = self.config["selector_hints"]["chat_inputs"]
        selector = ",".join(selectors)
        return bool(
            self.evaluate(
                f"""
                (() => {{
                  {VISIBLE_JS}
                  const inputs = Array.from(document.querySelectorAll({selector!r})).filter(isVisible);
                  const input = inputs[inputs.length - 1];
                  if (!input) return false;
                  input.focus();
                  if (input.isContentEditable) {{
                    input.innerText = '';
                  }} else {{
                    input.value = '';
                  }}
                  input.dispatchEvent(new InputEvent('input', {{ bubbles: true, inputType: 'deleteContentBackward' }}));
                  return true;
                }})()
                """
            )
        )

    def click_send(self) -> bool:
        if not ENABLE_REAL_SEND or self.config.get("dry_run", True):
            return False
        return bool(
            self.evaluate(
                f"""
                (() => {{
                  {VISIBLE_JS}
                  const nodes = Array.from(document.querySelectorAll('button,a,[role="button"],.btn,[class*="send"],[class*="btn"]')).filter(isVisible);
                  for (const node of nodes.reverse()) {{
                    const text = (node.innerText || node.value || node.getAttribute('aria-label') || node.title || '').trim();
                    if (text.includes('发送') || /send/i.test(text) || /send/i.test(node.className || '')) {{
                      if (node.disabled || node.getAttribute('aria-disabled') === 'true') continue;
                      node.click();
                      return true;
                    }}
                  }}
                  return false;
                }})()
                """
            )
        )

    def press_enter(self) -> None:
        if not ENABLE_REAL_SEND or self.config.get("dry_run", True):
            raise RuntimeError("真实发送已被安全开关禁用")
        self.client.call(
            "Input.dispatchKeyEvent",
            {
                "type": "keyDown",
                "windowsVirtualKeyCode": 13,
                "nativeVirtualKeyCode": 13,
                "key": "Enter",
                "code": "Enter",
            },
        )
        self.client.call(
            "Input.dispatchKeyEvent",
            {
                "type": "keyUp",
                "windowsVirtualKeyCode": 13,
                "nativeVirtualKeyCode": 13,
                "key": "Enter",
                "code": "Enter",
            },
        )

    def _message_text_count(self, text: str) -> int:
        needle = json.dumps(str(text).strip(), ensure_ascii=False)
        selectors = json.dumps(self.config["selector_hints"].get("chat_messages", []), ensure_ascii=False)
        return int(self.evaluate(
            f"""
            (() => {{
              const needle = {needle};
              const selectors = {selectors};
              const nodes = [];
              for (const selector of selectors) {{
                try {{ nodes.push(...document.querySelectorAll(selector)); }} catch (err) {{}}
              }}
              const text = nodes.map(node => (node.innerText || '').trim()).filter(Boolean);
              return text.filter(value => value.includes(needle)).length;
            }})()
            """
        ) or 0)

    def _chat_image_count(self) -> int:
        return int(self.evaluate(
            """
            (() => document.querySelectorAll(
              '.chat-message img,[class*="message"] img,[class*="msg"] img'
            ).length)()
            """
        ) or 0)

    def _wait_for_text_evidence(self, text: str, before_count: int) -> bool:
        deadline = time.time() + float(self.config.get("element_timeout", 5.0))
        while time.time() < deadline:
            if self._message_text_count(text) > before_count:
                return True
            time.sleep(0.25)
        return False

    def _wait_for_image_evidence(self, before_count: int) -> bool:
        deadline = time.time() + float(self.config.get("element_timeout", 5.0))
        while time.time() < deadline:
            if self._chat_image_count() > before_count:
                return True
            time.sleep(0.25)
        return False

    def send_text(self, text: str) -> bool:
        if not ENABLE_REAL_SEND or self.config.get("dry_run", True):
            raise RuntimeError("真实发送已被安全开关禁用")
        text = str(text).strip()
        if not text:
            return False
        before_count = self._message_text_count(text) if self.config.get("require_send_confirmation", True) else 0
        if not self.focus_chat_input():
            return False
        self.client.call("Input.insertText", {"text": text})
        self.sleep("delay_after_message")
        if self.click_send():
            self.sleep("delay_after_message")
        else:
            self.press_enter()
            self.sleep("delay_after_message")
        if not self.config.get("require_send_confirmation", True):
            return True
        return self._wait_for_text_evidence(text, before_count)

    def send_missing_materials(
        self,
        job_id: str,
        greeting: str,
        sent_parts: list[str],
        skipped_parts: list[str],
        ensure_input: Callable[[], bool] | None = None,
    ) -> None:
        """进入聊天界面后，逐项检查并只补发缺失的材料（v1.5 幂等补发）。

        判断依据（见 PRD 9.5 节）：
        - 打招呼语 / 作品集链接：聊天消息里已有相同文本，或本地账本记录过 → 跳过
        - 简历图片：只看本地账本（聊天里的头像也是图片，没法可靠区分）
        发出去的项追加到 sent_parts，跳过的项追加到 skipped_parts；
        发送失败直接抛异常，由调用方记录 sent_parts（已发出的部分不丢）。
        """
        if not ENABLE_REAL_SEND or self.config.get("dry_run", True):
            raise RuntimeError("真实发送已被安全开关禁用")
        already = self.state.sent_parts(job_id) if job_id else set()

        def input_ready() -> bool:
            # 有恢复回调时由它同时核对联系人，避免将内容发给
            # 消息页上一个已打开的对话。
            if ensure_input:
                return bool(ensure_input())
            return self._chat_input_visible()

        for part, text in text_materials(greeting, self.config):
            evidence_texts = [text]
            if part == "portfolio":
                # 兼容旧版本发出的裸链接，避免升级后重复发送作品集。
                evidence_texts.append(str(self.config.get("portfolio_url") or "").strip())
            has_evidence = any(value and self._message_text_count(value) > 0 for value in evidence_texts)
            if part in already or has_evidence:
                skipped_parts.append(part)
            elif input_ready() and self.send_text(text):
                sent_parts.append(part)
            elif part == "greeting":
                raise RuntimeError("未找到聊天输入框，打招呼发送失败")
            else:
                raise RuntimeError("作品集链接发送失败")

        resume_path = str(self.config.get("resume_image_path") or "").strip()
        if self.config.get("send_resume_image") and resume_path:
            if "resume_image" in already:
                skipped_parts.append("resume_image")
            elif input_ready() and self.send_resume_image(resume_path):
                sent_parts.append("resume_image")
            else:
                raise RuntimeError("简历图片上传/发送失败")

    def send_resume_image(self, path: str) -> bool:
        if not ENABLE_REAL_SEND or self.config.get("dry_run", True):
            raise RuntimeError("真实发送已被安全开关禁用")
        resume_path = str(Path(path).expanduser().resolve())
        before_images = self._chat_image_count() if self.config.get("require_send_confirmation", True) else 0
        self.open_upload_controls()
        document = self.client.call("DOM.getDocument", {"depth": -1, "pierce": True})
        root_id = document["root"]["nodeId"]
        nodes = self.client.call("DOM.querySelectorAll", {"nodeId": root_id, "selector": "input[type='file']"}).get("nodeIds", [])
        for node_id in nodes:
            try:
                self.client.call("DOM.setFileInputFiles", {"nodeId": node_id, "files": [resume_path]})
                self.sleep("delay_after_message")
                self.click_send()
                self.sleep("delay_after_message")
                if not self.config.get("require_send_confirmation", True):
                    return True
                return self._wait_for_image_evidence(before_images)
            except CDPError:
                continue
        return False

    def open_upload_controls(self) -> None:
        if not ENABLE_REAL_SEND or self.config.get("dry_run", True):
            raise RuntimeError("真实发送已被安全开关禁用")
        self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const words = ['图片', '上传', '附件', '简历', '文件'];
              const nodes = Array.from(document.querySelectorAll('button,a,[role="button"],.btn,[class*="upload"],[class*="image"],[class*="file"],span,div')).filter(isVisible);
              for (const node of nodes.reverse()) {{
                const text = (node.innerText || node.getAttribute('aria-label') || node.title || node.className || '').trim();
                if (words.some(word => text.includes(word)) || /upload|image|file/i.test(text)) {{
                  const clickable = node.closest('button,a,[role="button"],.btn') || node;
                  clickable.click();
                  return true;
                }}
              }}
              return false;
            }})()
            """
        )
        time.sleep(0.8)

    def scroll_job_list(self) -> None:
        try:
            self.client.call(
                "Input.dispatchMouseEvent",
                {"type": "mouseWheel", "x": 420, "y": 420, "deltaX": 0, "deltaY": 1500},
            )
        except Exception:
            self.evaluate(
                """
                (() => {
                  const container = document.querySelector('.job-list-container') || document.scrollingElement || document.documentElement;
                  container.scrollBy({ top: Math.max(500, window.innerHeight * 0.8), behavior: 'smooth' });
                  return true;
                })()
                """
            )
        time.sleep(float(self.config.get("scroll_wait", 1.5)))

    def scan_jobs(self, limit: int) -> list[dict[str, Any]]:
        jobs: list[dict[str, Any]] = []
        processed: set[str] = set()
        initial_url = self.evaluate("location.href") or ""
        search_url = initial_url if "/web/geek/jobs" in initial_url else str(self.config.get("target_url", ""))
        current_url = self.evaluate("location.href") or ""
        if "/web/geek/jobs" not in current_url and search_url:
            self.navigate(search_url)
        cards = self.wait_for_cards()
        configured_target = str(self.config.get("target_url", ""))
        if not cards and configured_target and configured_target != (self.evaluate("location.href") or ""):
            self.navigate(configured_target)
            search_url = configured_target
            cards = self.wait_for_cards()
        for card in cards:
            if len(jobs) >= limit:
                break
            job_key = str(card.get("job_key", ""))
            if not job_key or job_key in processed:
                continue
            processed.add(job_key)
            title = guess_title(str(card.get("text", "")))
            link = str(card.get("link", ""))
            if link:
                try:
                    self.navigate(link)
                    time.sleep(0.8)
                    detail = self.extract_current_job_detail(card)
                    detail["source_method"] = "detail_link"
                    jobs.append(detail)
                except Exception as exc:
                    jobs.append(
                        {
                            "job_key": job_key,
                            "index": card.get("index"),
                            "link": link,
                            "card_text": card.get("text", ""),
                            "title": title,
                            "company": guess_company(str(card.get("text", ""))),
                            "detail_text": "",
                            "page_url": self.evaluate("location.href") or "",
                            "scan_error": f"detail_link_failed: {exc}",
                        }
                    )
                continue

            clicked = self.click_card_by_key(job_key, title=title)
            if not clicked:
                jobs.append(
                    {
                        "job_key": job_key,
                        "index": card.get("index"),
                        "link": card.get("link", ""),
                        "card_text": card.get("text", ""),
                        "title": title,
                        "company": guess_company(str(card.get("text", ""))),
                        "detail_text": "",
                        "page_url": self.evaluate("location.href") or "",
                        "scan_error": "card_not_found_after_dom_refresh",
                    }
                )
                continue
            time.sleep(0.8)
            jobs.append(self.extract_current_job_detail(card))
        if search_url and "/web/geek/jobs" in search_url:
            try:
                self.navigate(search_url)
            except Exception:
                pass
        return jobs

    def scan_history_items(self, limit: int) -> list[dict[str, Any]]:
        items = self.evaluate(
            f"""
            (() => {{
              {VISIBLE_JS}
              const selectors = [
                '[class*="chat"] li',
                '[class*="chat"] [class*="item"]',
                '[class*="conversation"]',
                '[class*="message"]',
                '[class*="job"]',
                'li',
                '[role="listitem"]'
              ];
              const seen = new Set();
              const EMPTY_TEXTS = [
                '与您进行过沟通的 Boss 都会在左侧列表中显示',
                '与您进行过沟通的Boss都会在左侧列表中显示',
                '暂无沟通',
                '暂无消息',
                '没有更多'
              ];
              const out = [];
              for (const sel of selectors) {{
                for (const el of Array.from(document.querySelectorAll(sel))) {{
                  if (!isVisible(el)) continue;
                  const company = el.querySelector('.company-name,[class*="company-name"]')?.innerText?.trim() || '';
                  const title = el.querySelector('.job-name,.job-title,[class*="job-name"],[class*="job-title"]')?.innerText?.trim() || '';
                  if (!company || !title) continue;
                  const text = `${company} ${title}`;
                  if (EMPTY_TEXTS.some(empty => text.includes(empty))) continue;
                  const key = text.slice(0, 160);
                  if (seen.has(key)) continue;
                  seen.add(key);
                  const link = el.querySelector('a[href]')?.href || '';
                  out.push({{ text, link }});
                  if (out.length >= {int(limit)}) return out;
                }}
              }}
              return out;
            }})()
            """
        )
        return items or []

    def scan_jobs_with_scroll(self, limit: int) -> list[dict[str, Any]]:
        """Scan successive visible batches by scrolling the search result page."""
        jobs: list[dict[str, Any]] = []
        seen: set[str] = set()
        stagnant_rounds = 0
        # 一轮滚动后没有新增岗位就结束，避免 BOSS 虚拟列表反复扫描造成长时间假死。
        while len(jobs) < limit and stagnant_rounds < 1:
            batch = self.scan_jobs(limit)
            before = len(jobs)
            for job in batch:
                key = str(job.get("job_key") or job.get("link") or job.get("title") or "")
                if key and key not in seen:
                    seen.add(key)
                    jobs.append(job)
                    if len(jobs) >= limit:
                        break
            if len(jobs) == before:
                stagnant_rounds += 1
            else:
                stagnant_rounds = 0
            if len(jobs) >= limit or stagnant_rounds >= 3:
                break
            self.scroll_job_list()
        return jobs[:limit]

    def collect_card_links(
        self,
        limit: int,
        max_rounds: int = 12,
        should_stop: Callable[[], bool] | None = None,
    ) -> list[dict[str, Any]]:
        """第一段扫描：停留在列表页，只滚动收集岗位卡片，不进详情页。

        以前的做法是每读一个岗位就跳去详情页再跳回列表页，
        跳回会把列表重置到顶部，导致永远只能扫到第一屏。
        这里先把卡片（标题、公司、链接）收集完，详情页留到第二段统一读。
        """
        collected: list[dict[str, Any]] = []
        seen: set[str] = set()
        stagnant_rounds = 0
        rounds = 0
        while len(collected) < limit and stagnant_rounds < 2 and rounds < max_rounds:
            if should_stop and should_stop():
                break
            rounds += 1
            new_count = 0
            for card in self.list_cards():
                key = str(card.get("canon_id") or card.get("job_key") or "")
                if not key or key in seen:
                    continue
                seen.add(key)
                collected.append(card)
                new_count += 1
                if len(collected) >= limit:
                    break
            # 连续两轮滚动都没有新卡片，说明列表到底了
            stagnant_rounds = stagnant_rounds + 1 if new_count == 0 else 0
            if len(collected) < limit:
                self.scroll_job_list()
        return collected

    def fetch_job_details(
        self,
        cards: list[dict[str, Any]],
        skip_detail_ids: set[str] | None = None,
        detail_limit: int | None = None,
        should_stop: Callable[[], bool] | None = None,
        on_detail: Callable[[dict[str, Any]], None] | None = None,
    ) -> list[dict[str, Any]]:
        """第二段扫描：逐个打开收集到的详情链接读取完整 JD。

        skip_detail_ids 里的岗位（之前扫描已经看过）不再打开详情页，
        只保留卡片信息，节省时间也降低触发风控的概率。
        detail_limit 限制本次最多打开多少个详情页。
        """
        jobs: list[dict[str, Any]] = []
        fetched = 0
        for card in cards:
            if should_stop and should_stop():
                break
            canon = str(card.get("canon_id") or card.get("job_key") or "")
            link = str(card.get("link", ""))
            budget_used_up = detail_limit is not None and fetched >= detail_limit
            if not link or (skip_detail_ids and canon in skip_detail_ids) or budget_used_up:
                # 不读详情，只保留卡片上能看到的信息
                jobs.append(
                    {
                        "job_key": card.get("job_key", ""),
                        "canon_id": canon,
                        "index": card.get("index"),
                        "link": link,
                        "card_text": card.get("text", ""),
                        "title": guess_title(str(card.get("text", ""))),
                        "company": guess_company(str(card.get("text", ""))),
                        "detail_text": "",
                        "page_url": "",
                        "source_query": card.get("source_query", ""),
                        "detail_skipped": "seen_before" if (skip_detail_ids and canon in skip_detail_ids) else (
                            "detail_budget_exhausted" if budget_used_up else "no_link"
                        ),
                    }
                )
                continue
            try:
                self.navigate(link)
                time.sleep(0.8)
                detail = self.extract_current_job_detail(card)
                detail["canon_id"] = canon
                detail["source_query"] = card.get("source_query", "")
                detail["source_method"] = "detail_link"
                jobs.append(detail)
                fetched += 1
            except Exception as exc:
                jobs.append(
                    {
                        "job_key": card.get("job_key", ""),
                        "canon_id": canon,
                        "index": card.get("index"),
                        "link": link,
                        "card_text": card.get("text", ""),
                        "title": guess_title(str(card.get("text", ""))),
                        "company": guess_company(str(card.get("text", ""))),
                        "detail_text": "",
                        "page_url": self.evaluate("location.href") or "",
                        "source_query": card.get("source_query", ""),
                        "scan_error": f"detail_link_failed: {exc}",
                    }
                )
            else:
                if on_detail:
                    on_detail(detail)
        return jobs

    def chat_page_diagnostics(self) -> dict[str, Any]:
        return self.evaluate(
            """
            (() => {
              const text = (document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').trim();
              return {
                url: location.href,
                title: document.title,
                empty_history_hint: text.includes('与您进行过沟通的 Boss 都会在左侧列表中显示')
                  || text.includes('与您进行过沟通的Boss都会在左侧列表中显示'),
                login_hint: /登录|扫码|注册/.test(text),
              };
            })()
            """
        ) or {}

    def sleep(self, key: str) -> None:
        value = self.config.get(key, (0.8, 1.4))
        if key == "delay_between_jobs" and not self.config.get("dry_run", True) and ENABLE_REAL_SEND:
            value = clamp_delay(value)
        if isinstance(value, (list, tuple)) and len(value) == 2:
            time.sleep(random.uniform(float(value[0]), float(value[1])))
        else:
            time.sleep(float(value))

    def run(self) -> dict[str, int]:
        max_jobs = clamp_limit(self.config.get("max_jobs_per_run", HARD_MAX_SEND_PER_RUN), HARD_MAX_SEND_PER_RUN)
        stats = {"sent": 0, "dry_run": 0, "skipped": 0, "failed": 0}
        seen_without_progress = 0

        while stats["sent"] + stats["dry_run"] < max_jobs:
            if not self.config.get("dry_run", True) and self.state.sent_today() >= clamp_limit(self.config.get("daily_send_limit", 20), HARD_DAILY_SEND_LIMIT):
                break
            marker = self.detect_stop_marker()
            if marker:
                raise RuntimeError(f"检测到页面风险提示：{marker}。请手动处理后再继续。")

            cards = self.list_cards()
            candidate = None
            for card in cards:
                if self.config.get("resume", True) and self.state.has(card["job_key"]):
                    continue
                candidate = card
                break

            if not candidate:
                before = len(cards)
                self.scroll_job_list()
                after = len(self.list_cards())
                seen_without_progress = seen_without_progress + 1 if after <= before else 0
                if seen_without_progress >= 3:
                    break
                continue

            try:
                self.process_card(candidate, stats)
            except Exception as exc:
                stats["failed"] += 1
                self.state.record(candidate["job_key"], "failed", {"error": str(exc), "card": candidate})
            self.sleep("delay_between_jobs")

        return stats

    def process_card(self, card: dict[str, Any], stats: dict[str, int]) -> None:
        title = guess_title(str(card.get("text", "")))
        if not self.click_card_by_key(str(card.get("job_key", "")), title=title):
            self.click_card(int(card["index"]), title=title)
        time.sleep(1.2)
        if self.config.get("dry_run", True):
            stats["dry_run"] += 1
            self.state.record(card["job_key"], "dry_run", {"card": card})
            print(f"[dry_run] {short_card(card)}")
            return
        if not ENABLE_REAL_SEND:
            stats["dry_run"] += 1
            self.state.record(card["job_key"], "dry_run", {"card": card})
            return

        # 轮询等待按钮出现，避免页面还没渲染完就误判为“未找到按钮”
        contact_state = self.wait_contact_button()
        if contact_state == "stopped":
            raise RuntimeError("等待沟通按钮时检测到页面风险提示，请手动处理。")
        if contact_state == "contacted":
            # run 模式是全自动逐卡片处理、没有人工勾选环节，
            # 所以对「继续沟通」岗位保守跳过；想补发材料请走网页控制台勾选流程。
            stats["skipped"] += 1
            self.state.record(card["job_key"], "skipped_duplicate", {"card": card, "reason": "页面显示继续沟通"})
            print(f"[skipped_duplicate] {short_card(card)}")
            return
        if contact_state == "missing":
            raise RuntimeError("等待超时，未找到立即沟通/继续沟通按钮。")
        if not self.click_contact():
            raise RuntimeError("点击沟通按钮后未进入聊天页面。")
        # v1.5：统一走幂等补发逻辑，已发过的材料不会重发
        sent_parts: list[str] = []
        skipped_parts: list[str] = []
        greeting = str(self.config.get("greeting_text", "")).strip()
        try:
            context = {
                "company": guess_company(str(card.get("text", ""))),
                "title": title,
                "url": str(card.get("link") or ""),
            }
            self.send_missing_materials(
                str(card.get("job_key", "")),
                greeting,
                sent_parts,
                skipped_parts,
                ensure_input=lambda: self.recover_chat_input(context),
            )
        except Exception as exc:
            # 失败也要把已发出的部分记进账本，重试时不重复发送
            self.state.record(card["job_key"], "failed", {"card": card, "error": str(exc), "sent_parts": sent_parts})
            raise

        if sent_parts:
            stats["sent"] += 1
            self.state.record(card["job_key"], "sent", {"card": card, "sent_parts": sent_parts})
            print(f"[sent] {short_card(card)} -> {', '.join(sent_parts)}")
        else:
            stats["skipped"] += 1
            self.state.record(card["job_key"], "verified_sent", {"card": card, "skipped_parts": skipped_parts})
            print(f"[verified_sent] {short_card(card)} 聊天里已有全部材料")

    def process_plan_item(self, item: dict[str, Any]) -> dict[str, Any]:
        job_id = str(item.get("job_id") or item.get("job_key") or "")
        title = str(item.get("title") or "")
        company = str(item.get("company") or "")
        url = str(item.get("url") or item.get("link") or "")
        result = {
            "job_id": job_id,
            "company": company,
            "title": title,
            "url": url,
            "status": "pending",
            "sent_parts": [],
            "error": "",
        }

        if job_id and self.config.get("resume", True) and self.state.has(job_id):
            result["status"] = "skipped_duplicate"
            return result

        screening = item.get("screening") or {}
        if screening.get("decision") != "apply" and not self.config.get("send_caution_jobs", False):
            result["status"] = "skipped_caution"
            result["error"] = "谨慎岗位未自动发送；需先人工确认地点、JD 或岗位方向风险，或设置 send_caution_jobs=True"
            return result

        if self.config.get("dry_run", True) or not ENABLE_REAL_SEND:
            result["status"] = "dry_run"
            result["sent_parts"] = enabled_step_names(self.config)
            return result

        if self.state.sent_today() >= clamp_limit(self.config.get("daily_send_limit", 20), HARD_DAILY_SEND_LIMIT):
            result["status"] = "skipped_daily_limit"
            result["error"] = "已达到每日真实发送硬上限"
            return result

        if not url:
            result["status"] = "failed"
            result["error"] = "缺少岗位 URL，无法稳定打开 JD 页面"
            return result

        try:
            self.navigate(url)
            expected_id = canonical_job_id(url)
            current_id = canonical_job_id(str(self.evaluate("location.href") or ""))
            if expected_id and current_id != expected_id:
                result["status"] = "failed"
                result["error"] = "当前岗位页面与勾选记录不一致，已停止发送"
                return result
            marker = self.detect_stop_marker()
            if marker:
                result["status"] = "stopped"
                result["error"] = f"检测到页面风险提示：{marker}"
                return result

            # 改用轮询等待：页面经过安全检查中转后按钮才会渲染出来，
            # 只查一次会大面积误报“未找到按钮”
            contact_state = self.wait_contact_button()
            if contact_state == "stopped":
                result["status"] = "stopped"
                result["error"] = "等待沟通按钮时检测到页面风险提示"
                return result
            # v1.5：按钮显示「继续沟通」不再当作已投递直接跳过——
            # 点过一次「立即沟通」按钮就会变成这样，即使一条消息都没发。
            # 是否真正投过，进聊天页后按消息证据逐项判断（见 send_missing_materials）。
            if contact_state == "missing":
                result["status"] = "failed"
                result["error"] = "等待超时，未找到立即沟通/继续沟通按钮"
                return result
            if not self.click_contact():
                result["status"] = "failed"
                result["error"] = "点击沟通按钮后未进入聊天页面"
                return result
            # 逐项检查聊天证据，只补发缺失的材料
            greeting = str(item.get("greeting") or generate_greeting(item, self.config)).strip()
            result["skipped_parts"] = []
            self.send_missing_materials(
                job_id,
                greeting,
                result["sent_parts"],
                result["skipped_parts"],
                ensure_input=lambda: self.recover_chat_input(item),
            )

            if result["sent_parts"]:
                # 本次真的发出了内容（全新投递或补发缺失部分）
                result["status"] = "sent"
                if job_id:
                    self.state.record(job_id, "sent", {"plan_item": item, "sent_parts": result["sent_parts"]})
            else:
                # 所有开启的材料在聊天里都已存在 → 核实为已投递，写入账本下次直接跳过
                result["status"] = "verified_sent"
                result["error"] = "聊天记录已包含全部投递材料，本次未重复发送"
                if job_id:
                    self.state.record(job_id, "verified_sent", {"plan_item": item, "skipped_parts": result["skipped_parts"]})
            return result
        except Exception as exc:
            result["status"] = "failed"
            result["error"] = str(exc)
            if job_id:
                # 把已发出的部分一并记录，重投时不会重复发送这些项
                self.state.record(job_id, "failed", {"plan_item": item, "error": str(exc), "sent_parts": result["sent_parts"]})
            return result


def stable_job_key(card: dict[str, Any]) -> str:
    raw = str(card.get("id") or card.get("link") or card.get("text") or "")
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def canonical_job_id(link: str) -> str:
    """从详情链接里取出加密岗位 ID。

    BOSS 的详情链接形如 /job_detail/xxxx.html?lid=...&securityId=...，
    问号后面的参数每次打开都会变，只有 xxxx 这段 ID 是稳定的，
    所以用它来判断"这个岗位以前是不是见过"。
    """
    match = re.search(r"/job_detail/([\w~-]+)\.html", str(link or ""))
    return match.group(1) if match else ""


def short_card(card: dict[str, Any]) -> str:
    text = str(card.get("text", "")).replace("\n", " ").strip()
    return text[:80] + ("..." if len(text) > 80 else "")


def clean_guess(value: Any) -> str:
    text = str(value or "").replace("\n", " ").strip()
    return " ".join(text.split())


def guess_title(card_text: str) -> str:
    text = clean_guess(card_text).translate(BOSS_DIGIT_TRANSLATION)
    text = clean_guess(re.sub(r"[\ue000-\uf8ff]", "", text))
    if not text:
        return ""
    salary_marker = re.search(r"\d+\s*[-~—]\s*\d+\s*(元/天|/天|[kK])", text)
    if salary_marker and salary_marker.start() > 1:
        return text[: salary_marker.start()].strip()[:80]
    field_marker = re.search(
        r"\s(?:\d+\s*天/周|每周\s*\d+\s*天|\d+\s*个月|本科|大专|硕士|博士|学历不限|经验不限|在校/应届)",
        text,
    )
    if field_marker and field_marker.start() > 1:
        return text[: field_marker.start()].strip()[:80]
    parts = re_split_card(text)
    for part in parts[:5]:
        if any(keyword in part for keyword in ["产品", "AI", "AIGC", "Agent", "运营", "设计", "实习", "经理"]):
            return part[:80]
    return parts[0][:80] if parts else text[:80]


def guess_company(card_text: str) -> str:
    text = clean_guess(card_text).translate(BOSS_DIGIT_TRANSLATION)
    text = clean_guess(re.sub(r"[\ue000-\uf8ff]", "", text))
    match = re.search(
        r"(?:本科|大专|学历不限|硕士|博士|经验不限|在校/应届)\s+(.{2,40}?)\s+(?:深圳|北京|上海|广州|杭州|成都|武汉|南京|苏州|远程|线上)(?:[·\s]|$)",
        text,
    )
    if match:
        return match.group(1).strip()[:80]
    parts = re_split_card(card_text)
    for part in parts[1:8]:
        if any(token in part for token in ["公司", "科技", "网络", "设计", "文化", "信息", "智能"]):
            return part[:80]
    return ""


def re_split_card(text: str) -> list[str]:
    return [part.strip() for part in re.split(r" {2,}| · |｜|\\|", text) if part.strip()]
