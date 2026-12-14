from datetime import datetime, timezone
from pathlib import Path

from .state import StateStore
from .storage import read_json, write_json


SENT_STATUSES = {"sent", "verified_sent"}
FOLLOWUP_STAGES = {"talking", "interview", "closed"}


def followup_path(config):
    return Path(config["state_path"]).with_name("application_followups.json")


def read_followups(config):
    path = followup_path(config)
    return read_json(path) if path.exists() else {}


def application_records(config):
    followups = read_followups(config)
    state = StateStore(config["state_path"])
    records = {}
    for entry in state.data["records"]:
        if entry.get("status") not in SENT_STATUSES:
            continue
        key = str(entry["job_key"])
        if key in records:
            continue
        detail = entry.get("detail") or {}
        job = detail.get("plan_item") or detail.get("card") or {}
        followup = followups.get(key, {})
        records[key] = {
            "id": key,
            "company": job.get("company"),
            "role": job.get("title"),
            "sent_at": entry.get("created_at"),
            "materials": detail.get("sent_parts") or detail.get("skipped_parts") or [],
            "stage": followup.get("stage", "waiting"),
            "events": followup.get("events", []),
        }
    return list(records.values())


def add_followup(config, payload):
    key = str(payload.get("job_id") or "")
    stage = str(payload.get("stage") or "")
    text = str(payload.get("text") or "").strip()
    if stage not in FOLLOWUP_STAGES or not text:
        raise ValueError("请填写进展并选择有效阶段")
    if not any(record["id"] == key for record in application_records(config)):
        raise ValueError("仅可记录已投递岗位的进展")
    followups = read_followups(config)
    record = followups.setdefault(key, {"events": []})
    if record.get("stage") == "closed":
        raise ValueError("此岗位已结束跟进")
    if record.get("stage") == "interview" and stage == "talking":
        stage = "interview"
    record["stage"] = stage
    record["events"].append({
        "text": text,
        "kind": payload["stage"],
        "time": datetime.now(timezone.utc).isoformat(),
        "interview_at": str(payload.get("interview_at") or "") if payload["stage"] == "interview" else "",
    })
    path = followup_path(config)
    temporary = path.with_suffix(".tmp")
    write_json(temporary, followups)
    temporary.replace(path)
    return record
