from pathlib import Path


CONFIG = {
    # 保持 True。开源版的总开关 boss_autopilot/safety.py 里 ENABLE_REAL_SEND 默认是 False，
    # 开关关闭时这里改成 False 也不会真实发送。
    "dry_run": True,
    "max_jobs_per_run": 5,
    # 在 BOSS 页面筛选好岗位后，run 会使用当前页面，不会强制覆盖筛选。
    "target_url": "https://www.zhipin.com/web/geek/jobs",
    "send_greeting": True,
    "send_portfolio": True,
    "send_resume_image": True,
    "greeting_mode": "jd_tailored",
    # 仅 greeting_mode="fixed" 时原样发送；默认模式会根据完整 JD 自动生成。
    "greeting_text": "您好，我对该岗位方向比较感兴趣，也具备相关项目、学习或实习经历。看到岗位要求后觉得与我的背景有一定匹配，期待进一步沟通。",
    # 发送时会自动拼成完整句子：“您好，我的作品集中有更完整的项目思路……烦请查阅：<链接>”
    "portfolio_url": "",
    "resume_image_path": "",
    "screening": {
        "allow_five_days_per_week": True,
        "reject_six_days_per_week": True,
        "require_weekends_off": True,
    },
}
