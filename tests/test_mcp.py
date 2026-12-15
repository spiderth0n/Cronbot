import json
import subprocess
import sys

import pytest

from cronbot import mcp_server
from cronbot.mcp_server import TOOLS, handle


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CRONBOT_JOBS", str(tmp_path / "jobs.yaml"))
    monkeypatch.setenv("CRONBOT_DATA", str(tmp_path / "data"))
    return tmp_path


def rpc(method, params=None, mid=1):
    return handle({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})


def call(name, args=None):
    resp = rpc("tools/call", {"name": name, "arguments": args or {}})
    text = resp["result"]["content"][0]["text"]
    return resp["result"]["isError"], (json.loads(text) if not resp["result"]["isError"] else text)


def test_initialize_and_tools_list():
    r = rpc("initialize", {"protocolVersion": "2025-03-26"})
    assert r["result"]["protocolVersion"] == "2025-03-26"
    assert r["result"]["serverInfo"]["name"] == "cronbot" and "tools" in r["result"]["capabilities"]
    names = [t["name"] for t in rpc("tools/list")["result"]["tools"]]
    assert names == ["list_jobs", "add_job", "run_job", "get_status"]
    for t in TOOLS:
        assert t["inputSchema"]["type"] == "object"


def test_notifications_get_no_response_and_unknowns():
    assert handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert rpc("ping")["result"] == {}
    assert rpc("nope")["error"]["code"] == -32601
    assert rpc("tools/call", {"name": "ghost"})["error"]["code"] == -32602


def test_tools_end_to_end(env, fake):
    err, out = call("list_jobs")
    assert err and "not found" in out
    err, out = call("add_job", {"name": "ex", "type": "http", "url": "https://example.com", "every": "15m"})
    assert not err and out["added"]["name"] == "ex"
    err, out = call("add_job", {"name": "ex", "type": "http", "url": "https://example.com"})
    assert err and "already exists" in out
    err, out = call("add_job", {"name": "bad", "type": "watch", "url": "https://example.com"})
    assert err
    fake.set("https://example.com", "hello")
    err, out = call("run_job", {"name": "ex"})
    assert not err and out["result"]["ok"] and out["result"]["job"] == "ex"
    err, out = call("list_jobs")
    assert out["jobs"][0]["last_ok"] is True
    err, out = call("get_status")
    assert out["totals"]["ok"] == 1 and out["jobs"][0]["name"] == "ex"
    err, out = call("run_job", {"name": "ghost"})
    assert err and "unknown" in out
    err, out = call("run_job", {})
    assert err


def test_serve_loop_handles_garbage(env):
    import io

    out = io.StringIO()
    mcp_server.serve(io.StringIO('not json\n\n[1]\n{"jsonrpc":"2.0","id":5,"method":"ping"}\n'), out)
    lines = [json.loads(x) for x in out.getvalue().splitlines()]
    assert lines[0]["error"]["code"] == -32700 and lines[1]["error"]["code"] == -32700
    assert lines[2] == {"jsonrpc": "2.0", "id": 5, "result": {}}


def test_stdio_subprocess_handshake(tmp_path):
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    p = subprocess.run(
        [sys.executable, "-m", "cronbot", "--jobs", str(tmp_path / "j.yaml"), "--data", str(tmp_path), "mcp"],
        input="\n".join(json.dumps(m) for m in msgs) + "\n",
        capture_output=True, text=True, timeout=30,
    )
    lines = [json.loads(x) for x in p.stdout.splitlines()]
    assert [x["id"] for x in lines] == [1, 2]
    assert len(lines[1]["result"]["tools"]) == 4
