"""Reading and writing results under data/ and building status.json."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import Job

TIME_FMT = "%Y-%m-%dT%H:%M:%SZ"
HISTORY_CAP = 200
STATUS_HISTORY = 24


def utcnow() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime(TIME_FMT)


def parse_iso(value: str) -> datetime:
    return datetime.strptime(value, TIME_FMT).replace(tzinfo=UTC)


def job_dir(data_dir: Path, name: str) -> Path:
    return Path(data_dir) / name


def write_json(path: Path, obj: Any) -> None:
    """Atomic JSON write (temp file + rename)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, ensure_ascii=False, sort_keys=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def load_latest(data_dir: Path, name: str) -> dict | None:
    return read_json(job_dir(data_dir, name) / "latest.json")


def load_history(data_dir: Path, name: str) -> list[dict]:
    path = job_dir(data_dir, name) / "history.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def record_result(data_dir: Path, result: dict) -> None:
    d = job_dir(data_dir, result["job"])
    write_json(d / "latest.json", result)
    row = {k: result[k] for k in ("at", "ok", "duration_ms", "summary", "changed")}
    rows = load_history(data_dir, result["job"]) + [row]
    rows = rows[-HISTORY_CAP:]
    (d / "history.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )


def load_state(d: Path) -> dict:
    return read_json(d / "state.json", {}) or {}


def save_state(d: Path, state: dict) -> None:
    write_json(d / "state.json", state)


def build_status(jobs: list[Job], data_dir: Path, now: datetime | None = None) -> dict:
    now = now or utcnow()
    entries = []
    for job in jobs:
        latest = load_latest(data_dir, job.name)
        hist = load_history(data_dir, job.name)
        streak = 0
        for row in reversed(hist):
            if row.get("ok"):
                break
            streak += 1
        if not job.enabled:
            state = "disabled"
        elif latest is None:
            state = "pending"
        else:
            state = "ok" if latest["ok"] else "fail"
        entries.append(
            {
                "name": job.name,
                "type": job.type,
                "description": job.description,
                "url": job.params.get("url", ""),
                "every": job.every,
                "enabled": job.enabled,
                "state": state,
                "last_run": latest["at"] if latest else None,
                "duration_ms": latest["duration_ms"] if latest else None,
                "summary": latest["summary"] if latest else "Waiting for first run",
                "changed": bool(latest and latest.get("changed")),
                "error": latest.get("error") if latest else None,
                "consecutive_failures": streak,
                "history": [{"at": r["at"], "ok": r["ok"]} for r in hist[-STATUS_HISTORY:]],
            }
        )
    count = {s: sum(1 for e in entries if e["state"] == s) for s in ("ok", "fail", "pending", "disabled")}
    return {"schema": 1, "generated_at": iso(now), "totals": {"total": len(entries), **count}, "jobs": entries}


def write_status(jobs: list[Job], data_dir: Path, now: datetime | None = None) -> dict:
    status = build_status(jobs, Path(data_dir), now)
    write_json(Path(data_dir) / "status.json", status)
    return status
