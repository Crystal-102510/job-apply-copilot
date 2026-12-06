from __future__ import annotations

import json
import os
import sys
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen

from .cdp import CDPClient


CHROME_PATHS_MAC = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Google Chrome Canary.app/Contents/MacOS/Google Chrome Canary",
]


def chrome_paths_windows() -> list[str]:
    candidates = []
    for env_name in ["PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"]:
        root = os.environ.get(env_name, "").strip()
        if not root:
            continue
        candidates.extend(
            [
                str(Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe"),
                str(Path(root) / "Google" / "Chrome Beta" / "Application" / "chrome.exe"),
                str(Path(root) / "Google" / "Chrome SxS" / "Application" / "chrome.exe"),
            ]
        )
    return candidates


def endpoint(config: dict[str, Any], path: str) -> str:
    host = config["cdp_host"]
    port = config["cdp_port"]
    return f"http://{host}:{port}{path}"


def read_json(config: dict[str, Any], path: str, timeout: float = 3.0) -> Any:
    with urlopen(endpoint(config, path), timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def write_json(config: dict[str, Any], path: str, timeout: float = 3.0) -> Any:
    request = Request(endpoint(config, path), method="PUT")
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def is_debugger_ready(config: dict[str, Any]) -> bool:
    try:
        read_json(config, "/json/version", timeout=1.0)
        return True
    except Exception:
        return False


def debugger_probe(config: dict[str, Any]) -> dict[str, Any]:
    try:
        version = read_json(config, "/json/version", timeout=1.0)
        return {
            "ready": True,
            "browser": version.get("Browser", ""),
            "error": "",
        }
    except Exception as exc:
        return {
            "ready": False,
            "browser": "",
            "error": f"{type(exc).__name__}: {exc}",
        }


def chrome_path(platform_name: str | None = None) -> str:
    platform_name = platform_name or sys.platform
    candidates = chrome_paths_windows() if platform_name.startswith("win") else CHROME_PATHS_MAC
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    raise FileNotFoundError("未找到 Google Chrome，请确认已安装 Chrome。")


def direct_chrome_command(config: dict[str, Any], executable: str) -> list[str]:
    user_data_dir = Path(config["chrome_user_data_dir"]).expanduser()
    return [
        executable,
        f"--remote-debugging-port={config['cdp_port']}",
        f"--user-data-dir={user_data_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        str(config["target_url"]),
    ]


def background_chrome_command(config: dict[str, Any], executable: str, platform_name: str | None = None) -> list[str]:
    """Build the command used to launch the dedicated Chrome profile."""
    platform_name = platform_name or sys.platform
    if platform_name.startswith("win"):
        return direct_chrome_command(config, executable)
    app_name = "Google Chrome Canary" if "Canary" in executable else "Google Chrome"
    user_data_dir = Path(config["chrome_user_data_dir"]).expanduser()
    return [
        "/usr/bin/open",
        "-g",
        "-n",
        "-a",
        app_name,
        "--args",
        f"--remote-debugging-port={config['cdp_port']}",
        f"--user-data-dir={user_data_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        str(config["target_url"]),
    ]


def ensure_chrome(config: dict[str, Any]) -> bool:
    probe = debugger_probe(config)
    if probe["ready"]:
        return False
    user_data_dir = Path(config["chrome_user_data_dir"]).expanduser()
    user_data_dir.mkdir(parents=True, exist_ok=True)
    executable = chrome_path()
    command = (
        background_chrome_command(config, executable)
        if config.get("launch_in_background", True)
        else direct_chrome_command(config, executable)
    )
    subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + min(float(config.get("page_timeout", 30.0)), 8.0)
    while time.time() < deadline:
        probe = debugger_probe(config)
        if probe["ready"]:
            return True
        time.sleep(0.5)
    detail = f" 最后错误：{probe.get('error')}" if probe.get("error") else ""
    raise TimeoutError(f"Chrome 远程调试端口未就绪。{detail}")


def list_pages(config: dict[str, Any]) -> list[dict[str, Any]]:
    pages = read_json(config, "/json/list")
    return [page for page in pages if page.get("type") == "page"]


def open_new_page(config: dict[str, Any], url: str) -> dict[str, Any]:
    return write_json(config, f"/json/new?{quote(url, safe=':/?&=%')}")


def get_zhipin_page(config: dict[str, Any]) -> dict[str, Any]:
    # 后台启动时调试端口会先就绪，目标标签页稍后才出现；避免误连 about:blank。
    deadline = time.time() + float(config.get("page_timeout", 30.0))
    while time.time() < deadline:
        pages = list_pages(config)
        for page in pages:
            url = page.get("url", "")
            if "zhipin.com" in url and "/web/geek/jobs" in url:
                return page
        for page in pages:
            if "zhipin.com" in page.get("url", ""):
                return page
        time.sleep(0.25)
    return open_new_page(config, str(config["target_url"]))


def connect_to_zhipin(config: dict[str, Any]) -> CDPClient:
    ensure_chrome(config)
    page = get_zhipin_page(config)
    return connect_to_page(page, config)


def connect_to_page(page: dict[str, Any], config: dict[str, Any]) -> CDPClient:
    client = CDPClient.connect(page["webSocketDebuggerUrl"], timeout=float(config.get("page_timeout", 30.0)))
    client.call("Runtime.enable")
    client.call("Page.enable")
    client.call("DOM.enable")
    return client
