"""jobs.yaml loading, validation and saving."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
INTERVAL_RE = re.compile(r"^(\d+)([smhd])$")
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
DEFAULT_EVERY = "1h"
COMMON_KEYS = {"name", "type", "every", "enabled", "description"}

#: type -> (required keys, optional keys)
SPECS: dict[str, tuple[set[str], set[str]]] = {
    "http": ({"url"}, {"method", "expect_status", "contains", "timeout", "max_latency_ms"}),
    "watch": ({"url"}, {"selector", "regex", "attribute", "timeout"}),
    "rss": ({"url"}, {"limit", "timeout"}),
    "backup": ({"url"}, {"keep", "timeout"}),
}
JOB_TYPES = tuple(SPECS)


class ConfigError(ValueError):
    """Raised for an invalid or missing jobs file or job definition."""


def parse_interval(value: str) -> int:
    m = INTERVAL_RE.match(str(value).strip())
    if not m:
        raise ConfigError(f"invalid interval {value!r}; use e.g. 15m, 1h, 1d")
    seconds = int(m.group(1)) * UNITS[m.group(2)]
    if seconds < 60:
        raise ConfigError(f"interval {value!r} is below the 1m minimum")
    return seconds


@dataclass
class Job:
    name: str
    type: str
    every: str = DEFAULT_EVERY
    enabled: bool = True
    description: str = ""
    params: dict[str, Any] = field(default_factory=dict)

    @property
    def every_seconds(self) -> int:
        return parse_interval(self.every)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "type": self.type}
        if self.description:
            out["description"] = self.description
        out["every"] = self.every
        if not self.enabled:
            out["enabled"] = False
        out.update(self.params)
        return out


def _num(job: str, key: str, value: Any, lo: float, hi: float, integer: bool = False) -> None:
    ok = isinstance(value, int | float) and not isinstance(value, bool)
    if ok and integer and isinstance(value, float) and not value.is_integer():
        ok = False
    if not ok or not lo <= value <= hi:
        kind = "an integer" if integer else "a number"
        raise ConfigError(f"job {job!r}: {key} must be {kind} between {lo:g} and {hi:g}")


def job_from_dict(raw: Any) -> Job:
    """Validate one job mapping and return a Job. Unknown keys are rejected (typo guard)."""
    if not isinstance(raw, dict):
        raise ConfigError("each job must be a mapping")
    name = str(raw.get("name", ""))
    if not NAME_RE.match(name):
        raise ConfigError(f"invalid job name {name!r}: use lowercase letters, digits, '-' and '_'")
    jtype = raw.get("type")
    if jtype not in SPECS:
        raise ConfigError(f"job {name!r}: type must be one of {', '.join(JOB_TYPES)}")
    required, optional = SPECS[jtype]
    unknown = set(raw) - COMMON_KEYS - required - optional
    if unknown:
        raise ConfigError(f"job {name!r}: unknown keys for type {jtype}: {', '.join(sorted(unknown))}")
    missing = [k for k in sorted(required) if raw.get(k) in (None, "")]
    if missing:
        raise ConfigError(f"job {name!r}: missing required keys: {', '.join(missing)}")
    every = str(raw.get("every", DEFAULT_EVERY))
    parse_interval(every)
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ConfigError(f"job {name!r}: enabled must be true or false")
    params = {k: v for k, v in raw.items() if k not in COMMON_KEYS}
    url = str(params["url"])
    if not url.lower().startswith(("http://", "https://")):
        raise ConfigError(f"job {name!r}: url must start with http:// or https://")
    if "timeout" in params:
        _num(name, "timeout", params["timeout"], 1, 120)
    if jtype == "http":
        method = str(params.get("method", "GET")).upper()
        if method not in ("GET", "HEAD"):
            raise ConfigError(f"job {name!r}: method must be GET or HEAD")
        params["method"] = method
        if "expect_status" in params:
            _num(name, "expect_status", params["expect_status"], 100, 599, integer=True)
        if "max_latency_ms" in params:
            _num(name, "max_latency_ms", params["max_latency_ms"], 1, 600000)
        if "contains" in params and method == "HEAD":
            raise ConfigError(f"job {name!r}: contains needs method GET")
    elif jtype == "watch":
        has_sel, has_re = bool(params.get("selector")), bool(params.get("regex"))
        if has_sel == has_re:
            raise ConfigError(f"job {name!r}: set exactly one of selector or regex")
        if has_re:
            try:
                re.compile(str(params["regex"]))
            except re.error as exc:
                raise ConfigError(f"job {name!r}: bad regex: {exc}") from exc
        if "attribute" in params and not has_sel:
            raise ConfigError(f"job {name!r}: attribute only works with selector")
    elif jtype == "rss" and "limit" in params:
        _num(name, "limit", params["limit"], 1, 100, integer=True)
    elif jtype == "backup" and "keep" in params:
        _num(name, "keep", params["keep"], 1, 365, integer=True)
    return Job(name, jtype, every, enabled, str(raw.get("description", "")), params)


def load_jobs(path: str | Path) -> list[Job]:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"jobs file not found: {p}")
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{p}: invalid YAML: {exc}") from exc
    raw_jobs = doc.get("jobs") if isinstance(doc, dict) else None
    if raw_jobs is None:
        raw_jobs = []
    if not isinstance(raw_jobs, list):
        raise ConfigError(f"{p}: 'jobs' must be a list")
    jobs = [job_from_dict(r) for r in raw_jobs]
    names = [j.name for j in jobs]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ConfigError(f"{p}: duplicate job names: {', '.join(dupes)}")
    return jobs


HEADER = "# Cronbot jobs. Types: http, watch, rss, backup. See README.md for every option.\n"


def save_jobs(path: str | Path, jobs: list[Job]) -> None:
    body = yaml.safe_dump({"jobs": [j.to_dict() for j in jobs]}, sort_keys=False, allow_unicode=True)
    Path(path).write_text(HEADER + body, encoding="utf-8")


def add_job(path: str | Path, raw: dict[str, Any], replace: bool = False) -> Job:
    """Validate raw, then append it to the jobs file (creating the file if needed)."""
    job = job_from_dict(raw)
    jobs = load_jobs(path) if Path(path).exists() else []
    existing = [i for i, j in enumerate(jobs) if j.name == job.name]
    if existing and not replace:
        raise ConfigError(f"job {job.name!r} already exists (use replace to overwrite)")
    if existing:
        jobs[existing[0]] = job
    else:
        jobs.append(job)
    save_jobs(path, jobs)
    return job
