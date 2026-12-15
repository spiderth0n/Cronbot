"""Command line: cronbot run | add | list | status | site | mcp."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import __version__
from .config import JOB_TYPES, ConfigError, add_job, load_jobs
from .runner import run_jobs
from .store import load_latest, write_status

DASHBOARD = Path(__file__).parent / "dashboard"
ADD_KEYS = ("url", "selector", "regex", "attribute", "expect_status", "contains", "limit", "keep",
            "timeout", "method", "description")


def build_site(data_dir: Path, out: Path) -> Path:
    """Assemble the Pages site: dashboard files plus data/ (results only, no raw state)."""
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(DASHBOARD, out)
    if data_dir.exists():
        shutil.copytree(
            data_dir, out / "data", ignore=shutil.ignore_patterns("state.json", "*.tmp", ".gitkeep")
        )
    else:
        (out / "data").mkdir()
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return out


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cronbot", description="Serverless scheduled robot for GitHub Actions.")
    p.add_argument("--version", action="version", version="cronbot " + __version__)
    p.add_argument("--jobs", default="jobs.yaml", help="jobs file (default jobs.yaml)")
    p.add_argument("--data", default="data", help="results directory (default data)")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run due jobs (or the named jobs)")
    r.add_argument("names", nargs="*", help="job names; omit to run every job that is due")
    r.add_argument("--all", action="store_true", help="run every enabled job regardless of schedule")
    r.add_argument("--strict", action="store_true", help="exit 1 if any job failed")

    a = sub.add_parser("add", help="add a job to jobs.yaml")
    a.add_argument("name")
    a.add_argument("--type", required=True, choices=JOB_TYPES)
    a.add_argument("--url", required=True)
    a.add_argument("--every", default="1h")
    a.add_argument("--selector")
    a.add_argument("--regex")
    a.add_argument("--attribute")
    a.add_argument("--expect-status", type=int, dest="expect_status")
    a.add_argument("--contains")
    a.add_argument("--limit", type=int)
    a.add_argument("--keep", type=int)
    a.add_argument("--timeout", type=float)
    a.add_argument("--method")
    a.add_argument("--description")
    a.add_argument("--replace", action="store_true")

    sub.add_parser("list", help="list jobs and their last result")
    sub.add_parser("status", help="rewrite and print status.json summary")
    s = sub.add_parser("site", help="build the static dashboard site")
    s.add_argument("--out", default="site")
    s.add_argument("--serve", type=int, metavar="PORT", help="serve the built site locally")
    sub.add_parser("mcp", help="run the MCP server on stdio")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    jobs_path, data_dir = Path(args.jobs), Path(args.data)
    try:
        if args.cmd == "run":
            jobs = load_jobs(jobs_path)
            results = run_jobs(jobs, data_dir, names=args.names or None, force=args.all)
            for r in results:
                print(f"{'OK  ' if r['ok'] else 'FAIL'} {r['job']:<24} {r['summary']}")
            if not results:
                print("nothing due")
            return 1 if args.strict and any(not r["ok"] for r in results) else 0
        if args.cmd == "add":
            raw = {"name": args.name, "type": args.type, "every": args.every}
            raw.update({k: getattr(args, k) for k in ADD_KEYS if getattr(args, k) is not None})
            job = add_job(jobs_path, raw, replace=args.replace)
            print(f"added {job.name} ({job.type}, every {job.every}) to {jobs_path}")
            return 0
        if args.cmd == "list":
            for j in load_jobs(jobs_path):
                latest = load_latest(data_dir, j.name)
                last = (("ok " if latest["ok"] else "FAIL ") + latest["at"]) if latest else "never run"
                flag = "" if j.enabled else " [disabled]"
                print(f"{j.name:<24} {j.type:<7} every {j.every:<5} {last}{flag}")
            return 0
        if args.cmd == "status":
            t = write_status(load_jobs(jobs_path), data_dir)["totals"]
            print(f"{t['total']} jobs: {t['ok']} ok, {t['fail']} failing, {t['pending']} pending")
            print(f"wrote {data_dir / 'status.json'}")
            return 0
        if args.cmd == "site":
            out = build_site(data_dir, Path(args.out))
            print(f"site built in {out}/")
            if args.serve:
                import functools
                from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

                handler = functools.partial(SimpleHTTPRequestHandler, directory=str(out))
                print(f"serving http://localhost:{args.serve}/ (Ctrl+C to stop)")
                try:
                    ThreadingHTTPServer(("127.0.0.1", args.serve), handler).serve_forever()
                except KeyboardInterrupt:
                    pass
            return 0
        if args.cmd == "mcp":
            import os

            os.environ.setdefault("CRONBOT_JOBS", str(jobs_path))
            os.environ.setdefault("CRONBOT_DATA", str(data_dir))
            from .mcp_server import serve

            serve()
            return 0
    except ConfigError as exc:
        print(f"cronbot: {exc}", file=sys.stderr)
        return 2
    return 2
