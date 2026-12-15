from datetime import UTC, datetime

from cronbot import net
from cronbot.config import job_from_dict
from cronbot.runner import run_job
from cronbot.store import load_history, load_latest

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def make(**kw):
    base = {"name": "j", "type": "http", "url": "https://example.com"}
    base.update(kw)
    return job_from_dict(base)


def test_http_ok_and_failures(fake, tmp_path):
    fake.set("https://example.com", "<h1>Example Domain</h1>", elapsed_ms=40)
    r = run_job(make(contains="Example Domain", expect_status=200), tmp_path, NOW)
    assert r["ok"] and "200" in r["summary"] and r["details"]["latency_ms"] == 40

    r = run_job(make(contains="nope"), tmp_path, NOW)
    assert not r["ok"] and "missing" in r["summary"]

    fake.set("https://example.com", "x", status=503)
    r = run_job(make(), tmp_path, NOW)
    assert not r["ok"] and "503" in r["summary"]
    fake.set("https://example.com", "x", status=404)
    assert run_job(make(expect_status=404), tmp_path, NOW)["ok"]

    fake.set("https://example.com", "x", elapsed_ms=900)
    r = run_job(make(max_latency_ms=500), tmp_path, NOW)
    assert not r["ok"] and "slow" in r["summary"]


def test_http_network_error_is_a_result_not_a_crash(fake, tmp_path):
    fake.fail("https://example.com", net.FetchError("name resolution failed"))
    r = run_job(make(), tmp_path, NOW)
    assert r["ok"] is False and "FetchError" in r["error"]
    assert load_latest(tmp_path, "j")["ok"] is False


def test_head_method(fake, tmp_path):
    fake.set("https://example.com", "")
    assert run_job(make(method="head"), tmp_path, NOW)["ok"]
    assert fake.calls[-1][0] == "HEAD"


def test_watch_selector_baseline_change_unchanged(fake, tmp_path):
    job = make(type="watch", selector=".price")
    fake.set("https://example.com", '<p class="price">$10</p>')
    r1 = run_job(job, tmp_path, NOW)
    assert r1["ok"] and not r1["changed"] and r1["summary"].startswith("Baseline")
    r2 = run_job(job, tmp_path, NOW)
    assert not r2["changed"] and r2["summary"].startswith("Unchanged")
    fake.set("https://example.com", '<p class="price">$8</p>')
    r3 = run_job(job, tmp_path, NOW)
    assert r3["changed"] and "$10" in r3["summary"] and "$8" in r3["summary"]
    assert [h["changed"] for h in load_history(tmp_path, "j")] == [False, False, True]


def test_watch_regex_and_no_match(fake, tmp_path):
    job = make(type="watch", regex=r"Price:\s*(\d+\.\d+)")
    fake.set("https://example.com", "<b>Price: 12.50 USD</b>")
    assert run_job(job, tmp_path, NOW)["details"]["value"] == "12.50"
    fake.set("https://example.com", "nothing here")
    r = run_job(job, tmp_path, NOW)
    assert not r["ok"] and "nothing matched" in r["summary"]
    wholematch = make(name="k", type="watch", regex=r"\d+ items")
    fake.set("https://example.com", "we have 42 items")
    assert run_job(wholematch, tmp_path, NOW)["details"]["value"] == "42 items"


def test_watch_attribute(fake, tmp_path):
    job = make(type="watch", selector="meta[name=price]", attribute="content")
    fake.set("https://example.com", '<meta name="price" content="99">')
    assert run_job(job, tmp_path, NOW)["details"]["value"] == "99"


RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>One</title><link>https://e.com/1</link><pubDate>Mon, 14 Dec 2026</pubDate><description>&lt;p&gt;Hi&lt;/p&gt;</description></item>
<item><title>Two</title><link>https://e.com/2</link></item></channel></rss>"""
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A</title>
<link href="https://e.com/a"/><updated>2026-12-01T00:00:00Z</updated><summary>S</summary></entry></feed>"""


def test_rss_digest_and_new_items(fake, tmp_path):
    job = make(type="rss", limit=5)
    fake.set("https://example.com", RSS)
    r = run_job(job, tmp_path, NOW)
    assert r["ok"] and r["details"] == {"new": 2, "items": 2} and r["changed"]
    digest = (tmp_path / "j" / "digest.md").read_text()
    assert "[One](https://e.com/1)" in digest and "**NEW**" in digest
    r = run_job(job, tmp_path, NOW)
    assert r["details"]["new"] == 0 and not r["changed"]
    assert "**NEW**" not in (tmp_path / "j" / "digest.md").read_text()


def test_rss_atom_limit_and_errors(fake, tmp_path):
    fake.set("https://example.com", ATOM)
    r = run_job(make(type="rss"), tmp_path, NOW)
    assert r["ok"] and "https://e.com/a" in (tmp_path / "j" / "digest.md").read_text()
    fake.set("https://example.com", RSS)
    assert run_job(make(type="rss", limit=1), tmp_path, NOW)["details"]["items"] == 1
    fake.set("https://example.com", "<html>not a feed")
    assert not run_job(make(type="rss"), tmp_path, NOW)["ok"]
    fake.set("https://example.com", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>')
    r = run_job(make(type="rss"), tmp_path, NOW)
    assert not r["ok"] and "DTD" in r["summary"]


def test_backup_saves_only_on_change_and_prunes(fake, tmp_path):
    job = make(type="backup", keep=2)
    fake.set("https://example.com", '{"b": 1, "a": 2}')
    r = run_job(job, tmp_path, datetime(2026, 12, 1, tzinfo=UTC))
    assert r["ok"] and r["changed"] and r["details"]["snapshots"] == 1
    snap = next((tmp_path / "j" / "backups").glob("*.json"))
    assert snap.read_text().index('"a"') < snap.read_text().index('"b"')  # canonical order
    r = run_job(job, tmp_path, datetime(2026, 12, 2, tzinfo=UTC))
    assert not r["changed"] and r["details"]["snapshots"] == 1
    for day, body in ((3, '{"v": 1}'), (4, '{"v": 2}')):
        fake.set("https://example.com", body)
        run_job(job, tmp_path, datetime(2026, 12, day, tzinfo=UTC))
    names = sorted(p.name for p in (tmp_path / "j" / "backups").glob("*.json"))
    assert names == ["20261203T000000Z.json", "20261204T000000Z.json"]


def test_backup_rejects_non_json(fake, tmp_path):
    fake.set("https://example.com", "<html>")
    r = run_job(make(type="backup"), tmp_path, NOW)
    assert not r["ok"] and "not JSON" in r["summary"]
