#!/usr/bin/env python3
"""开源前隐私扫描：只报告「文件:行号 类型」，不打印命中的原文，避免把密钥再抄一遍。

用法：
  python3 scripts/privacy_scan.py <目录>                # 扫描工作区文件
  python3 scripts/privacy_scan.py --git <仓库目录>       # 扫描 git 全部历史（git log -p --all）

额外的个人关键字（姓名、手机号片段等）可以放进环境变量 PRIVACY_WORDS，用英文逗号分隔，
这样关键字本身不会被写进仓库。
"""
import os
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    "OpenAI/Anthropic 等密钥": r"\b(sk-[A-Za-z0-9_\-]{16,}|sk-ant-[A-Za-z0-9_\-]{16,})",
    "GitHub token": r"\bgh[pousr]_[A-Za-z0-9]{20,}",
    "云服务密钥": r"\b(AKIA[0-9A-Z]{16}|LTAI[0-9A-Za-z]{12,})",
    "通用 key/token/secret 赋值": r"(?i)(api[_-]?key|secret|token|password|passwd|cookie|authorization)\s*[:=]\s*['\"][^'\"\s]{8,}",
    "BOSS 登录相关 cookie 名": r"(?i)(wt2|zp_token|__zp_stoken__|bst|zp_at|geek_zp_token)\s*[=:]",
    "Bearer 头": r"(?i)bearer\s+[A-Za-z0-9\-_.=]{20,}",
    "私钥": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "手机号": r"(?<!\d)1[3-9]\d{9}(?!\d)",
    "邮箱": r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}",
    "本机绝对路径": r"(/Users/[A-Za-z0-9_\-]+|C:\\\\Users\\\\[^\\\\\s]+)",
    "身份证号": r"(?<!\d)\d{17}[\dXx](?!\d)",
}

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".next", "dist", ".wrangler", ".vinext"}
SKIP_SUFFIX = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2", ".zip", ".pdf", ".pyc"}
ALLOW_EMAIL = {"noreply@anthropic.com", "you@example.com"}


def extra_words():
    raw = os.environ.get("PRIVACY_WORDS", "")
    return [w.strip() for w in raw.split(",") if w.strip()]


def check_line(line):
    hits = []
    for name, pat in PATTERNS.items():
        for m in re.finditer(pat, line):
            if name == "邮箱" and (m.group(0) in ALLOW_EMAIL or m.group(0).endswith("@example.com")):
                continue
            hits.append(name)
            break
    for w in extra_words():
        if w in line:
            hits.append("自定义关键字")
            break
    return hits


def scan_dir(root):
    count = 0
    for p in sorted(Path(root).rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts) or not p.is_file():
            continue
        if p.suffix.lower() in SKIP_SUFFIX:
            continue
        if p.suffix.lower() in {".db", ".sqlite", ".sqlite3", ".jsonl", ".log"}:
            print(f"{p}: 数据/日志文件，不应进入开源仓库")
            count += 1
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError as e:
            print(f"{p}: 读不到（{e.strerror}）")
            count += 1
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for h in check_line(line):
                print(f"{p}:{i}: {h}")
                count += 1
    return count


def scan_git(repo):
    out = subprocess.run(["git", "-C", repo, "log", "-p", "--all", "--no-color"],
                         capture_output=True, text=True, errors="ignore")
    if out.returncode != 0:
        print(f"git 读取失败：{out.stderr.strip()}")
        return 1
    commit, fname, count = "", "", 0
    for line in out.stdout.splitlines():
        if line.startswith("commit "):
            commit = line.split()[1][:8]
        elif line.startswith("+++ b/"):
            fname = line[6:]
        elif line.startswith(("+", "-")) and not line.startswith(("+++", "---")):
            for h in check_line(line):
                print(f"commit {commit} {fname}: {h}")
                count += 1
    return count


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--git":
        n = scan_git(sys.argv[2])
    elif len(sys.argv) == 2:
        n = scan_dir(sys.argv[1])
    else:
        print(__doc__)
        sys.exit(2)
    print(f"\n共 {n} 处需要人工确认（误报也算，逐条看）。")
    sys.exit(1 if n else 0)
