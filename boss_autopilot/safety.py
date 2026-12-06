"""Conservative defaults and non-overridable sending limits."""

# ⚠️ 风险：真实发送可能导致账号被限制。仅在自己的账号低频使用；改成 True 的后果自负。
ENABLE_REAL_SEND = False

HARD_MAX_SEND_PER_RUN = 5
HARD_DAILY_SEND_LIMIT = 20
HARD_MIN_DELAY_BETWEEN_JOBS = (30.0, 90.0)


def clamp_limit(value: object, hard_limit: int) -> int:
    try:
        return max(0, min(int(value), hard_limit))
    except (TypeError, ValueError):
        return hard_limit


def clamp_delay(value: object) -> tuple[float, float]:
    try:
        low, high = float(value[0]), float(value[1])  # type: ignore[index]
    except (TypeError, ValueError, IndexError, KeyError):
        low, high = HARD_MIN_DELAY_BETWEEN_JOBS
    low = max(HARD_MIN_DELAY_BETWEEN_JOBS[0], low)
    high = max(HARD_MIN_DELAY_BETWEEN_JOBS[1], high, low)
    return low, high
