from __future__ import annotations

import json
from threading import RLock
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STATE_FILE_LOCK = RLock()


class StateStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = self._load()

    def _load(self) -> dict[str, Any]:
        with STATE_FILE_LOCK:
            if not self.path.exists():
                return {"sent_job_keys": [], "records": []}
            with self.path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        data.setdefault("sent_job_keys", [])
        data.setdefault("records", [])
        return data

    def has(self, job_key: str) -> bool:
        return job_key in set(self.data.get("sent_job_keys", []))

    def record(self, job_key: str, status: str, detail: dict[str, Any] | None = None) -> None:
        detail = detail or {}
        # v1.5：verified_sent 表示"进聊天页核实过，三样材料都已存在"，
        # 和 sent 一样计入已投递账本，下次直接跳过
        if status in {"sent", "verified_sent"} and job_key not in self.data["sent_job_keys"]:
            self.data["sent_job_keys"].append(job_key)
        self.data["records"].append(
            {
                "job_key": job_key,
                "status": status,
                "detail": detail,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self.save()

    def sent_parts(self, job_key: str) -> set[str]:
        """汇总某岗位历史上已经成功发出去的材料项（v1.5）。

        无论记录状态是 sent 还是 failed（中途失败），
        detail 里的 sent_parts 都是"确认发出去了"的部分，
        重投时这些项不再重复发送。
        """
        parts: set[str] = set()
        for record in self.data.get("records", []):
            if record.get("job_key") != job_key:
                continue
            detail = record.get("detail") or {}
            for part in detail.get("sent_parts") or []:
                parts.add(str(part))
        return parts

    def save(self) -> None:
        # The web console reads the ledger while a delivery worker updates it.
        with STATE_FILE_LOCK:
            with self.path.open("w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)

    def total_sent(self) -> int:
        return len(self.data.get("sent_job_keys", []))

    def sent_today(self) -> int:
        today = datetime.now().astimezone().date()
        count = 0
        for record in self.data.get("records", []):
            if record.get("status") != "sent":
                continue
            created_at = record.get("created_at", "")
            try:
                record_date = datetime.fromisoformat(created_at).astimezone().date()
            except (TypeError, ValueError):
                continue
            if record_date == today:
                count += 1
        return count

    def remaining_today(self, limit: int) -> int:
        return max(0, int(limit) - self.sent_today())
