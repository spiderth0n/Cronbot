"""Built-in job types. Each handler takes (job, ctx) and returns an Outcome."""

from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import net
from .config import Job
from .selector import select_first_text
from .store import iso, load_state, save_state, write_json

DEFAULT_TIMEOUT = 20.0


class JobError(Exception):
    """A job-level failure with a human-readable message."""


@dataclass
class Context:
    dir: Path
    now: datetime


@dataclass
class Outcome:
    ok: bool
    summary: str
    changed: bool = False
    details: dict = field(default_factory=dict)


def _clip(value: str, n: int = 160) -> str:
    return value if len(value) <= n else value[: n - 1] + "…"


def _get(job: Job, **kw) -> net.Response:
    timeout = float(job.params.get("timeout", DEFAULT_TIMEOUT))
    return net.fetch(job.params["url"], timeout=timeout, **kw)


def run_http(job: Job, ctx: Context) -> Outcome:
    p = job.params
    resp = _get(job, method=p.get("method", "GET"))
    problems = []
    if "expect_status" in p:
        if resp.status != p["expect_status"]:
            problems.append(f"status {resp.status}, expected {p['expect_status']}")
    elif resp.status >= 400:
        problems.append(f"status {resp.status}")
    if "contains" in p and str(p["contains"]) not in resp.text():
        problems.append(f"body missing {p['contains']!r}")
    if "max_latency_ms" in p and resp.elapsed_ms > p["max_latency_ms"]:
        problems.append(f"slow: {resp.elapsed_ms} ms > {p['max_latency_ms']} ms")
    details = {"status": resp.status, "latency_ms": resp.elapsed_ms}
    if problems:
        return Outcome(False, "; ".join(problems), details=details)
    return Outcome(True, f"HTTP {resp.status} in {resp.elapsed_ms} ms", details=details)


def run_watch(job: Job, ctx: Context) -> Outcome:
    p = job.params
    resp = _get(job)
    if resp.status >= 400:
        raise JobError(f"HTTP {resp.status}")
    html = resp.text()
    if p.get("selector"):
        value = select_first_text(html, p["selector"], p.get("attribute"))
    else:
        m = re.search(p["regex"], html, re.S)
        value = (m.group(1) if m and m.groups() else m.group(0)) if m else None
    if value is None:
        return Outcome(False, "nothing matched " + ("selector " + p["selector"] if p.get("selector") else "regex"))
    value = value.strip()[:2000]
    state = load_state(ctx.dir)
    prev = state.get("value")
    changed = prev is not None and prev != value
    state.update(value=value, checked_at=iso(ctx.now))
    if changed or "changed_at" not in state:
        state["changed_at"] = iso(ctx.now) if changed else None
    save_state(ctx.dir, state)
    if prev is None:
        summary = "Baseline: " + repr(_clip(value, 100))
    elif changed:
        summary = f"Changed: {_clip(prev, 70)!r} -> {_clip(value, 70)!r}"
    else:
        summary = "Unchanged: " + repr(_clip(value, 100))
    return Outcome(True, summary, changed, {"value": value, "previous": prev})


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_feed(xml_text: str) -> list[dict]:
    """Parse RSS 2.0 or Atom into [{title, link, published, summary}]."""
    head = xml_text[:4096].upper()
    if "<!DOCTYPE" in head or "<!ENTITY" in head:
        raise JobError("feed rejected: DTD/entity declarations are not allowed")
    try:
        root = ET.fromstring(xml_text.lstrip("\ufeff").strip())
    except ET.ParseError as exc:
        raise JobError(f"feed is not valid XML: {exc}") from exc
    items = []
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        row = {"title": "", "link": "", "published": "", "summary": ""}
        for child in el:
            name = _local(child.tag)
            text = (child.text or "").strip()
            if name == "title":
                row["title"] = text
            elif name == "link":
                row["link"] = child.get("href") or text
            elif name in ("pubDate", "published", "updated", "date") and not row["published"]:
                row["published"] = text
            elif name in ("description", "summary") and not row["summary"]:
                row["summary"] = re.sub(r"<[^>]+>", "", text)[:280]
        items.append(row)
    return items


def run_rss(job: Job, ctx: Context) -> Outcome:
    limit = int(job.params.get("limit", 10))
    resp = _get(job)
    if resp.status >= 400:
        raise JobError(f"HTTP {resp.status}")
    items = parse_feed(resp.text())[:limit]
    if not items:
        return Outcome(False, "feed has no items")
    state = load_state(ctx.dir)
    seen = set(state.get("seen", []))
    keys = [i["link"] or i["title"] for i in items]
    new = [i for i, k in zip(items, keys, strict=True) if k not in seen]
    state["seen"] = (keys + [k for k in state.get("seen", []) if k not in keys])[:500]
    save_state(ctx.dir, state)
    lines = [f"# Digest: {job.name}", "", f"_Generated {iso(ctx.now)} - {len(new)} new of {len(items)}_", ""]
    for i in items:
        mark = "**NEW** " if i in new else ""
        title = f"[{i['title']}]({i['link']})" if i["link"] else i["title"]
        lines.append(f"- {mark}{title} ({i['published']})" if i["published"] else f"- {mark}{title}")
    ctx.dir.mkdir(parents=True, exist_ok=True)
    (ctx.dir / "digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_json(ctx.dir / "items.json", items)
    return Outcome(True, f"{len(new)} new of {len(items)} items", bool(new), {"new": len(new), "items": len(items)})


def run_backup(job: Job, ctx: Context) -> Outcome:
    keep = int(job.params.get("keep", 10))
    resp = _get(job)
    if resp.status >= 400:
        raise JobError(f"HTTP {resp.status}")
    try:
        doc = json.loads(resp.text())
    except json.JSONDecodeError as exc:
        raise JobError(f"response is not JSON: {exc}") from exc
    canonical = json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    state = load_state(ctx.dir)
    changed = state.get("sha256") != digest
    bdir = ctx.dir / "backups"
    if changed:
        bdir.mkdir(parents=True, exist_ok=True)
        stamp = ctx.now.strftime("%Y%m%dT%H%M%SZ")
        (bdir / f"{stamp}.json").write_text(canonical, encoding="utf-8")
        for old in sorted(bdir.glob("*.json"))[:-keep]:
            old.unlink()
        state.update(sha256=digest, saved_at=iso(ctx.now))
        save_state(ctx.dir, state)
    n = len(list(bdir.glob("*.json"))) if bdir.exists() else 0
    summary = f"Saved new snapshot ({n} kept)" if changed else f"No change ({n} snapshots kept)"
    return Outcome(True, summary, changed, {"sha256": digest[:12], "snapshots": n, "bytes": len(canonical)})


HANDLERS: dict[str, Callable[[Job, Context], Outcome]] = {
    "http": run_http,
    "watch": run_watch,
    "rss": run_rss,
    "backup": run_backup,
}
