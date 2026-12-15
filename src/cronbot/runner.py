"""Run jobs, decide which are due, and refresh status.json."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from .config import ConfigError, Job
from .jobs import HANDLERS, Context
from .store import iso, job_dir, load_latest, parse_iso, record_result, utcnow, write_status

#: Actions cron fires a little late/early; treat a job as due slightly before its interval.
SLACK_SECONDS = 90


def is_due(job: Job, data_dir: Path, now: datetime) -> bool:
    if not job.enabled:
        return False
    latest = load_latest(data_dir, job.name)
    if latest is None:
        return True
    elapsed = (now - parse_iso(latest["at"])).total_seconds()
    return elapsed >= job.every_seconds - SLACK_SECONDS


def run_job(job: Job, data_dir: Path, now: datetime | None = None) -> dict:
    """Run one job, never raising: failures become a result with ok=False."""
    now = now or utcnow()
    data_dir = Path(data_dir)
    ctx = Context(job_dir(data_dir, job.name), now)
    ctx.dir.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    error = None
    try:
        outcome = HANDLERS[job.type](job, ctx)
        ok, summary, changed, details = outcome.ok, outcome.summary, outcome.changed, outcome.details
    except Exception as exc:  # job code talks to the network; any failure is a result, not a crash
        ok, summary, changed, details = False, f"{type(exc).__name__}: {exc}", False, {}
        error = summary
    if not ok and error is None:
        error = summary
    result = {
        "job": job.name,
        "type": job.type,
        "ok": ok,
        "at": iso(now),
        "duration_ms": int((time.monotonic() - start) * 1000),
        "summary": summary,
        "changed": changed,
        "error": error,
        "details": details,
    }
    record_result(data_dir, result)
    return result


def run_jobs(
    jobs: list[Job],
    data_dir: Path,
    names: list[str] | None = None,
    force: bool = False,
    now: datetime | None = None,
) -> list[dict]:
    """Run selected jobs (due ones by default), then rewrite status.json for all jobs."""
    now = now or utcnow()
    if names:
        known = {j.name for j in jobs}
        missing = [n for n in names if n not in known]
        if missing:
            raise ConfigError("unknown job(s): " + ", ".join(missing))
        selected = [j for j in jobs if j.name in names]
        force = True
    else:
        selected = jobs
    results = []
    for job in selected:
        if not job.enabled and not names:
            continue
        if force or is_due(job, data_dir, now):
            results.append(run_job(job, data_dir, now))
    write_status(jobs, data_dir, now)
    return results
