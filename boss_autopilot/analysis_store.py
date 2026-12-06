from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from .rules import classify_job, sort_jobs_by_match
from .storage import read_json, write_jsonl


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  job_id TEXT PRIMARY KEY,
  canon_id TEXT NOT NULL DEFAULT '',
  company TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  url TEXT NOT NULL DEFAULT '',
  raw_text TEXT NOT NULL,
  extracted_json TEXT NOT NULL DEFAULT '{}',
  quality_json TEXT NOT NULL DEFAULT '{}',
  screening_json TEXT NOT NULL DEFAULT '{}',
  match_score INTEGER NOT NULL DEFAULT 0,
  match_level TEXT NOT NULL DEFAULT 'low',
  matched_evidence_json TEXT NOT NULL DEFAULT '[]',
  capability_gaps_json TEXT NOT NULL DEFAULT '[]',
  required_capabilities_json TEXT NOT NULL DEFAULT '[]',
  score_version TEXT NOT NULL DEFAULT '',
  first_seen TEXT NOT NULL DEFAULT '',
  last_seen TEXT NOT NULL DEFAULT '',
  jd_hash TEXT NOT NULL,
  scan_count INTEGER NOT NULL DEFAULT 1
)
"""


class AnalysisStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute(SCHEMA)
        self.connection.execute("CREATE INDEX IF NOT EXISTS jobs_match_idx ON jobs(match_score DESC)")
        self.connection.execute("CREATE INDEX IF NOT EXISTS jobs_last_seen_idx ON jobs(last_seen DESC)")
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def upsert_complete_jobs(self, jobs: list[dict[str, Any]]) -> int:
        saved = 0
        for job in jobs:
            quality = job.get("quality") or {}
            raw_text = str(job.get("raw_text") or "").strip()
            if not quality.get("complete_jd") or not raw_text:
                continue
            job_id = str(job.get("job_id") or job.get("canon_id") or "").strip()
            if not job_id:
                continue
            screening = job.get("screening") or {}
            jd_hash = hashlib.sha1(raw_text.encode("utf-8")).hexdigest()
            params = {
                "job_id": job_id,
                "canon_id": str(job.get("canon_id") or ""),
                "company": str(job.get("company") or ""),
                "title": str(job.get("title") or ""),
                "url": str(job.get("url") or ""),
                "raw_text": raw_text,
                "extracted_json": json.dumps(job.get("extracted") or {}, ensure_ascii=False),
                "quality_json": json.dumps(quality, ensure_ascii=False),
                "screening_json": json.dumps(screening, ensure_ascii=False),
                "match_score": int(screening.get("match_score") or 0),
                "match_level": str(screening.get("match_level") or "low"),
                "matched_evidence_json": json.dumps(screening.get("matched_evidence") or [], ensure_ascii=False),
                "capability_gaps_json": json.dumps(screening.get("capability_gaps") or [], ensure_ascii=False),
                "required_capabilities_json": json.dumps(screening.get("required_capabilities") or [], ensure_ascii=False),
                "score_version": str(screening.get("score_version") or ""),
                "first_seen": str(job.get("first_seen") or ""),
                "last_seen": str(job.get("last_seen") or ""),
                "jd_hash": jd_hash,
            }
            self.connection.execute(
                """
                INSERT INTO jobs (
                  job_id, canon_id, company, title, url, raw_text, extracted_json,
                  quality_json, screening_json, match_score, match_level,
                  matched_evidence_json, capability_gaps_json, required_capabilities_json,
                  score_version, first_seen, last_seen, jd_hash
                ) VALUES (
                  :job_id, :canon_id, :company, :title, :url, :raw_text, :extracted_json,
                  :quality_json, :screening_json, :match_score, :match_level,
                  :matched_evidence_json, :capability_gaps_json, :required_capabilities_json,
                  :score_version, :first_seen, :last_seen, :jd_hash
                )
                ON CONFLICT(job_id) DO UPDATE SET
                  canon_id=excluded.canon_id,
                  company=excluded.company,
                  title=excluded.title,
                  url=CASE WHEN excluded.url <> '' THEN excluded.url ELSE jobs.url END,
                  raw_text=excluded.raw_text,
                  extracted_json=excluded.extracted_json,
                  quality_json=excluded.quality_json,
                  screening_json=excluded.screening_json,
                  match_score=excluded.match_score,
                  match_level=excluded.match_level,
                  matched_evidence_json=excluded.matched_evidence_json,
                  capability_gaps_json=excluded.capability_gaps_json,
                  required_capabilities_json=excluded.required_capabilities_json,
                  score_version=excluded.score_version,
                  first_seen=CASE WHEN jobs.first_seen <> '' THEN jobs.first_seen ELSE excluded.first_seen END,
                  last_seen=excluded.last_seen,
                  jd_hash=excluded.jd_hash,
                  scan_count=jobs.scan_count + 1
                """,
                params,
            )
            saved += 1
        self.connection.commit()
        return saved

    def rows(self, limit: int | None = None) -> list[dict[str, Any]]:
        where = ""
        limit_sql = f"LIMIT {max(1, int(limit))}" if limit else ""
        records = self.connection.execute(
            f"SELECT * FROM jobs {where} ORDER BY match_score DESC, last_seen DESC {limit_sql}"
        ).fetchall()
        out: list[dict[str, Any]] = []
        for record in records:
            row = dict(record)
            out.append(
                {
                    "job_id": row["job_id"],
                    "canon_id": row["canon_id"],
                    "company": row["company"],
                    "title": row["title"],
                    "url": row["url"],
                    "raw_text": row["raw_text"],
                    "extracted": json.loads(row["extracted_json"]),
                    "quality": json.loads(row["quality_json"]),
                    "screening": json.loads(row["screening_json"]),
                    "first_seen": row["first_seen"],
                    "last_seen": row["last_seen"],
                    "jd_hash": row["jd_hash"],
                    "scan_count": row["scan_count"],
                }
            )
        return out

    def summary(self) -> dict[str, Any]:
        row = self.connection.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN match_level='high' THEN 1 ELSE 0 END) AS high,
                   SUM(CASE WHEN match_level='medium' THEN 1 ELSE 0 END) AS medium,
                   SUM(CASE WHEN match_level='low' THEN 1 ELSE 0 END) AS low
            FROM jobs
            """
        ).fetchone()
        return {key: int(row[key] or 0) for key in ["total", "high", "medium", "low"]}


def backfill_registry(store: AnalysisStore, registry_path: str | Path, config: dict[str, Any]) -> int:
    path = Path(registry_path)
    if not path.exists():
        return 0
    registry = read_json(path)
    jobs: list[dict[str, Any]] = []
    for identity, record in registry.items():
        if not (record or {}).get("complete_jd"):
            continue
        job = {
            "job_id": str(identity),
            "canon_id": str(identity),
            "company": record.get("company", ""),
            "title": record.get("title", ""),
            "url": record.get("url", ""),
            "raw_text": record.get("raw_text", ""),
            "extracted": record.get("extracted", {}),
            "quality": record.get("quality", {}),
            "first_seen": record.get("first_seen", ""),
            "last_seen": record.get("last_seen", ""),
        }
        job["screening"] = classify_job(job, config)
        jobs.append(job)
    return store.upsert_complete_jobs(sort_jobs_by_match(jobs))


def persist_analysis_jobs(jobs: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    store = AnalysisStore(config["analysis_db_path"])
    try:
        if store.summary()["total"] == 0:
            backfill_registry(store, config["artifact_paths"]["scan_registry"], config)
        saved = store.upsert_complete_jobs(jobs)
        rows = store.rows()
        write_jsonl(config["artifact_paths"]["analysis_export"], rows)
        return {"saved": saved, "summary": store.summary()}
    finally:
        store.close()
