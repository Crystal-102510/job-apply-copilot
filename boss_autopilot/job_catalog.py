from __future__ import annotations

from pathlib import Path
from typing import Any

from .analysis_store import AnalysisStore
from .rules import sort_jobs_by_match
from .storage import read_json


def load_job_catalog(
    config: dict[str, Any], current_jobs: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Return complete historical JDs plus the latest scan, deduplicated by job id."""
    if current_jobs is None:
        scan_path = Path(config["artifact_paths"]["job_scan"])
        scan = read_json(scan_path) if scan_path.exists() else {}
        current_jobs = list(scan.get("jobs", []))

    historical: list[dict[str, Any]] = []
    database_path = Path(config["analysis_db_path"])
    if database_path.exists():
        store = AnalysisStore(database_path)
        try:
            historical = store.rows()
        finally:
            store.close()

    by_id: dict[str, dict[str, Any]] = {}
    for job in historical:
        item = dict(job)
        item["catalog_source"] = "history"
        item.setdefault("novelty", "seen_before")
        by_id[str(item.get("job_id") or item.get("canon_id"))] = item
    for job in current_jobs:
        item = dict(job)
        item.setdefault("catalog_source", "current_scan")
        by_id[str(item.get("job_id") or item.get("canon_id"))] = item

    return sort_jobs_by_match([job for key, job in by_id.items() if key])
