"""MCP server (stdio, newline-delimited JSON-RPC 2.0) exposing Cronbot as tools.

Tools: list_jobs, add_job, run_job, get_status.
Paths come from CRONBOT_JOBS (default jobs.yaml) and CRONBOT_DATA (default data).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .config import JOB_TYPES, ConfigError, add_job, load_jobs
from .runner import run_jobs
from .store import load_latest, write_status

PROTOCOL_VERSION = "2024-11-05"

_JOB_FIELDS: dict[str, Any] = {
    "name": {"type": "string", "description": "Unique job id: lowercase letters, digits, - and _."},
    "type": {"type": "string", "enum": list(JOB_TYPES), "description": "Job type."},
    "url": {"type": "string", "description": "http(s) URL to check, watch, read or back up."},
    "every": {"type": "string", "description": "Interval such as 15m, 1h or 1d (default 1h)."},
    "description": {"type": "string", "description": "Optional human description."},
    "selector": {"type": "string", "description": "watch: CSS selector (use this or regex)."},
    "regex": {"type": "string", "description": "watch: regex; group 1 (or whole match) is the value."},
    "attribute": {"type": "string", "description": "watch: read this attribute instead of text."},
    "expect_status": {"type": "integer", "description": "http: required status code."},
    "contains": {"type": "string", "description": "http: text that must appear in the body."},
    "limit": {"type": "integer", "description": "rss: max items in the digest."},
    "keep": {"type": "integer", "description": "backup: snapshots to keep."},
}

TOOLS = [
    {
        "name": "list_jobs",
        "description": "List configured Cronbot jobs with their schedule and last result.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "add_job",
        "description": "Add a job to jobs.yaml. Types: http (uptime), watch (page/price change), "
        "rss (digest), backup (JSON snapshot).",
        "inputSchema": {
            "type": "object",
            "properties": {**_JOB_FIELDS, "replace": {"type": "boolean", "description": "Overwrite same name."}},
            "required": ["name", "type", "url"],
        },
    },
    {
        "name": "run_job",
        "description": "Run one job now, record its result and refresh status.json.",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Job name."}},
            "required": ["name"],
        },
    },
    {
        "name": "get_status",
        "description": "Return the dashboard status: totals and per-job state, last run, summary.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _paths() -> tuple[Path, Path]:
    return Path(os.environ.get("CRONBOT_JOBS", "jobs.yaml")), Path(os.environ.get("CRONBOT_DATA", "data"))


def call_tool(name: str, args: dict[str, Any]) -> Any:
    jobs_path, data_dir = _paths()
    if name == "list_jobs":
        out = []
        for j in load_jobs(jobs_path):
            latest = load_latest(data_dir, j.name)
            out.append(
                {**j.to_dict(), "last_run": latest and latest["at"], "last_ok": latest and latest["ok"],
                 "last_summary": latest and latest["summary"]}
            )
        return {"jobs": out}
    if name == "add_job":
        raw = {k: v for k, v in args.items() if k != "replace" and v is not None}
        job = add_job(jobs_path, raw, replace=bool(args.get("replace")))
        return {"added": job.to_dict()}
    if name == "run_job":
        job_name = args.get("name")
        if not job_name:
            raise ConfigError("name is required")
        results = run_jobs(load_jobs(jobs_path), data_dir, names=[str(job_name)])
        return {"result": results[0]}
    if name == "get_status":
        return write_status(load_jobs(jobs_path), data_dir)
    raise KeyError(name)


def handle(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Handle one JSON-RPC message; returns a response or None for notifications."""
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:  # notification (e.g. notifications/initialized)
        return None

    def ok(result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def err(code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}

    if method == "initialize":
        version = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL_VERSION
        return ok(
            {
                "protocolVersion": version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "cronbot", "version": __version__},
            }
        )
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        params = msg.get("params") or {}
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in {t["name"] for t in TOOLS}:
            return err(-32602, f"unknown tool: {name}")
        try:
            payload = call_tool(name, args)
            return ok({"content": [{"type": "text", "text": json.dumps(payload, indent=2)}], "isError": False})
        except (ConfigError, OSError) as exc:
            return ok({"content": [{"type": "text", "text": f"error: {exc}"}], "isError": True})
    return err(-32601, f"method not found: {method}")


def serve(stdin=None, stdout=None) -> None:
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict):
                raise ValueError("not an object")
        except ValueError:
            resp: dict[str, Any] | None = {
                "jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"},
            }
        else:
            resp = handle(msg)
        if resp is not None:
            stdout.write(json.dumps(resp) + "\n")
            stdout.flush()
