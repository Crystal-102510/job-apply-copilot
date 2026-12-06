from __future__ import annotations

from typing import Any


def explain_error(error: Any) -> dict[str, Any]:
    text = str(error or "").strip() or "未知错误"
    lowered = text.lower()
    title = "操作没有完成"
    suggestions = ["可以先刷新控制台，再重新执行一次。"]

    if any(token in lowered for token in ["timed out", "timeout", "超时"]):
        title = "网络或页面加载超时"
        suggestions = [
            "先检查网络是否正常。",
            "如果 BOSS 页面一直转圈，手动刷新 BOSS 或重启专用 Chrome。",
            "岗位很多时可以减少本次扫描数量后再试。",
        ]
    elif any(token in lowered for token in ["connection refused", "urlopen error", "network is unreachable", "远程调试端口未就绪"]):
        title = "没有连上专用 Chrome"
        suggestions = [
            "先运行 prepare 或重新启动网页控制台。",
            "确认电脑上已安装 Google Chrome。",
            "如果刚启动 Chrome，请等几秒后再点一次。",
        ]
    elif any(token in lowered for token in ["memoryerror", "out of memory", "cannot allocate memory", "killed"]):
        title = "电脑内存可能不足"
        suggestions = [
            "关闭其他占内存的软件后再试。",
            "减少每次扫描的岗位数量。",
            "如果电脑配置较弱，建议一次只处理少量岗位。",
        ]
    elif "登录 boss" in lowered or "登录" in text and "BOSS" in text:
        title = "还没有登录 BOSS"
        suggestions = [
            "请先在弹出的专用 Chrome 里登录 BOSS。",
            "登录后停留在岗位列表页，再回到控制台点击获取完整 JD。",
        ]
    elif any(token in text for token in ["验证码", "安全验证", "访问频繁", "拖动滑块"]):
        title = "BOSS 出现安全验证或访问频繁"
        suggestions = [
            "工具不会绕过验证码或风控。",
            "请在 Chrome 里手动处理验证；如果是访问频繁，建议今天先停止真实投递。",
            "处理后重新扫描，不要直接续投旧批次。",
        ]
    elif "简历图片不存在" in text or "resume_image_path" in text:
        title = "简历图片路径不正确"
        suggestions = [
            "在设置里重新填写简历图片路径。",
            "确认文件没有被移动或删除。",
            "如果暂时不发简历图片，可以先关闭发送简历图片。",
        ]
    elif "portfolio_url" in text or "作品集" in text:
        title = "作品集链接还没配置好"
        suggestions = [
            "在设置里填写作品集链接。",
            "确认链接能在浏览器中正常打开。",
            "如果本次不发作品集，可以先关闭发送作品集。",
        ]

    return {
        "title": title,
        "message": text,
        "suggestions": suggestions,
        "display": f"{title}：{text}\n处理建议：\n- " + "\n- ".join(suggestions),
    }
