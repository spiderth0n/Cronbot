import pytest

from cronbot.config import (
    ConfigError,
    add_job,
    job_from_dict,
    load_jobs,
    parse_interval,
)


def test_parse_interval():
    assert parse_interval("15m") == 900
    assert parse_interval("1h") == 3600
    assert parse_interval("2d") == 172800
    for bad in ("5", "0m", "30s", "x", "1w"):
        with pytest.raises(ConfigError):
            parse_interval(bad)


def test_valid_jobs():
    j = job_from_dict({"name": "a-1", "type": "http", "url": "https://example.com", "expect_status": 200})
    assert j.every == "1h" and j.params["method"] == "GET"
    w = job_from_dict({"name": "w", "type": "watch", "url": "https://x.io", "regex": "price: (\\d+)"})
    assert w.type == "watch"


@pytest.mark.parametrize(
    "raw",
    [
        {"name": "Bad Name", "type": "http", "url": "https://x.io"},
        {"name": "a", "type": "nope", "url": "https://x.io"},
        {"name": "a", "type": "http"},
        {"name": "a", "type": "http", "url": "ftp://x.io"},
        {"name": "a", "type": "http", "url": "https://x.io", "bogus": 1},
        {"name": "a", "type": "http", "url": "https://x.io", "expect_status": 999},
        {"name": "a", "type": "http", "url": "https://x.io", "method": "HEAD", "contains": "x"},
        {"name": "a", "type": "watch", "url": "https://x.io"},
        {"name": "a", "type": "watch", "url": "https://x.io", "selector": "h1", "regex": "x"},
        {"name": "a", "type": "watch", "url": "https://x.io", "regex": "("},
        {"name": "a", "type": "rss", "url": "https://x.io", "limit": 0},
        {"name": "a", "type": "backup", "url": "https://x.io", "keep": 1.5},
        {"name": "a", "type": "http", "url": "https://x.io", "every": "10s"},
        {"name": "a", "type": "http", "url": "https://x.io", "enabled": "yes"},
        "not a mapping",
    ],
)
def test_invalid_jobs(raw):
    with pytest.raises(ConfigError):
        job_from_dict(raw)


def test_load_missing_and_duplicates(tmp_path):
    with pytest.raises(ConfigError):
        load_jobs(tmp_path / "nope.yaml")
    p = tmp_path / "jobs.yaml"
    p.write_text("jobs:\n- {name: a, type: http, url: https://x.io}\n- {name: a, type: http, url: https://y.io}\n")
    with pytest.raises(ConfigError, match="duplicate"):
        load_jobs(p)
    p.write_text("jobs: [")
    with pytest.raises(ConfigError, match="YAML"):
        load_jobs(p)


def test_add_roundtrip(tmp_path):
    p = tmp_path / "jobs.yaml"
    add_job(p, {"name": "one", "type": "http", "url": "https://example.com", "every": "15m"})
    add_job(p, {"name": "two", "type": "rss", "url": "https://example.com/feed", "limit": 5})
    jobs = load_jobs(p)
    assert [j.name for j in jobs] == ["one", "two"]
    assert jobs[0].every == "15m" and jobs[1].params["limit"] == 5
    with pytest.raises(ConfigError, match="already exists"):
        add_job(p, {"name": "one", "type": "http", "url": "https://other.io"})
    add_job(p, {"name": "one", "type": "http", "url": "https://other.io"}, replace=True)
    assert load_jobs(p)[0].params["url"] == "https://other.io"


def test_repo_jobs_yaml_is_valid():
    from pathlib import Path

    jobs = load_jobs(Path(__file__).parent.parent / "jobs.yaml")
    assert {j.type for j in jobs} == {"http", "watch", "rss", "backup"}
