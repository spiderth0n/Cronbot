import json
from datetime import UTC, datetime, timedelta

from cronbot.config import job_from_dict
from cronbot.runner import is_due, run_jobs
from cronbot.store import build_status, load_history, read_json, write_status

T0 = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def jobs():
    return [
        job_from_dict({"name": "fast", "type": "http", "url": "https://a.io", "every": "15m"}),
        job_from_dict({"name": "slow", "type": "http", "url": "https://b.io", "every": "1d"}),
        job_from_dict({"name": "off", "type": "http", "url": "https://c.io", "enabled": False}),
    ]


def test_due_logic(fake, tmp_path):
    fake.set("https://a.io", "ok")
    fake.set("https://b.io", "ok")
    js = jobs()
    assert is_due(js[0], tmp_path, T0) and not is_due(js[2], tmp_path, T0)
    results = run_jobs(js, tmp_path, now=T0)
    assert [r["job"] for r in results] == ["fast", "slow"]
    assert run_jobs(js, tmp_path, now=T0 + timedelta(minutes=5)) == []
    # cron jitter: 14 minutes counts as due for a 15m job
    assert [r["job"] for r in run_jobs(js, tmp_path, now=T0 + timedelta(minutes=14))] == ["fast"]
    again = run_jobs(js, tmp_path, force=True, now=T0 + timedelta(minutes=15))
    assert [r["job"] for r in again] == ["fast", "slow"]


def test_named_run_ignores_schedule_and_unknown_raises(fake, tmp_path):
    import pytest

    from cronbot.config import ConfigError

    fake.set("https://b.io", "ok")
    js = jobs()
    run_jobs(js, tmp_path, now=T0)
    assert len(run_jobs(js, tmp_path, names=["slow"], now=T0)) == 1
    with pytest.raises(ConfigError, match="unknown"):
        run_jobs(js, tmp_path, names=["ghost"])


def test_status_json_contents(fake, tmp_path):
    fake.set("https://a.io", "ok")
    fake.set("https://b.io", "oops", status=500)
    js = jobs()
    run_jobs(js, tmp_path, now=T0)
    status = read_json(tmp_path / "status.json")
    assert status["schema"] == 1 and status["generated_at"] == "2026-12-15T12:00:00Z"
    assert status["totals"] == {"total": 3, "ok": 1, "fail": 1, "pending": 0, "disabled": 1}
    by = {j["name"]: j for j in status["jobs"]}
    assert by["fast"]["state"] == "ok" and by["slow"]["state"] == "fail"
    assert by["off"]["state"] == "disabled" and by["slow"]["consecutive_failures"] == 1
    json.dumps(status)


def test_pending_before_first_run_and_failure_streak(fake, tmp_path):
    js = jobs()[:2]
    assert {j["state"] for j in build_status(js, tmp_path, T0)["jobs"]} == {"pending"}
    fake.set("https://a.io", "x", status=500)
    fake.set("https://b.io", "x")
    for i in range(3):
        run_jobs(js, tmp_path, force=True, now=T0 + timedelta(minutes=i))
    st = write_status(js, tmp_path, T0)
    assert st["jobs"][0]["consecutive_failures"] == 3 and len(st["jobs"][0]["history"]) == 3


def test_history_is_capped(fake, tmp_path):
    from cronbot.runner import run_job
    from cronbot.store import HISTORY_CAP

    fake.set("https://a.io", "ok")
    j = jobs()[0]
    for i in range(HISTORY_CAP + 5):
        run_job(j, tmp_path, T0 + timedelta(minutes=i))
    assert len(load_history(tmp_path, "fast")) == HISTORY_CAP
