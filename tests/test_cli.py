import json

from cronbot.cli import build_site, main
from cronbot.config import load_jobs


def test_add_and_list_and_run(fake, tmp_path, capsys):
    jobs, data = str(tmp_path / "jobs.yaml"), str(tmp_path / "data")
    base = ["--jobs", jobs, "--data", data]
    assert main([*base, "add", "site", "--type", "http", "--url", "https://example.com",
                 "--every", "15m", "--contains", "Example"]) == 0
    assert main([*base, "add", "w", "--type", "watch", "--url", "https://example.com", "--selector", "h1"]) == 0
    assert [j.name for j in load_jobs(jobs)] == ["site", "w"]
    fake.set("https://example.com", "<h1>Example Domain</h1>")
    capsys.readouterr()
    assert main([*base, "run"]) == 0
    out = capsys.readouterr().out
    assert "OK" in out and "site" in out and "Baseline" in out
    assert main([*base, "run"]) == 0 and "nothing due" in capsys.readouterr().out
    assert main([*base, "run", "--all"]) == 0
    assert main([*base, "list"]) == 0 and "site" in capsys.readouterr().out
    assert json.loads((tmp_path / "data" / "status.json").read_text())["totals"]["ok"] == 2


def test_run_strict_exit_code(fake, tmp_path):
    jobs, data = str(tmp_path / "jobs.yaml"), str(tmp_path / "data")
    main(["--jobs", jobs, "add", "bad", "--type", "http", "--url", "https://example.com"])
    fake.set("https://example.com", "x", status=500)
    assert main(["--jobs", jobs, "--data", data, "run"]) == 0
    assert main(["--jobs", jobs, "--data", data, "run", "--all", "--strict"]) == 1


def test_add_errors(tmp_path, capsys):
    jobs = str(tmp_path / "jobs.yaml")
    assert main(["--jobs", jobs, "add", "x", "--type", "watch", "--url", "https://e.com"]) == 2
    assert "selector or regex" in capsys.readouterr().err
    assert main(["--jobs", str(tmp_path / "missing.yaml"), "list"]) == 2


def test_status_command_and_site(fake, tmp_path):
    jobs, data, out = str(tmp_path / "jobs.yaml"), tmp_path / "data", tmp_path / "site"
    main(["--jobs", jobs, "add", "a", "--type", "http", "--url", "https://example.com"])
    assert main(["--jobs", jobs, "--data", str(data), "status"]) == 0
    (data / "a").mkdir(exist_ok=True)
    (data / "a" / "state.json").write_text("{}")
    build_site(data, out)
    assert (out / "index.html").exists() and (out / "data" / "status.json").exists()
    assert not (out / "data" / "a" / "state.json").exists()
    assert (out / ".nojekyll").exists()
