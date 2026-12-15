import json
import re
from pathlib import Path

DASH = Path(__file__).parent.parent / "src" / "cronbot" / "dashboard"
ROOT = Path(__file__).parent.parent


def test_manifest_is_installable():
    m = json.loads((DASH / "manifest.webmanifest").read_text())
    assert m["display"] == "standalone" and m["start_url"] == "./" and m["short_name"]
    sizes = {i["sizes"] for i in m["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(i.get("purpose") == "maskable" for i in m["icons"])
    for icon in m["icons"]:
        assert (DASH / icon["src"]).exists(), icon["src"]


def test_icons_are_valid_pngs():
    for name, size in (("icon-192.png", 192), ("icon-512.png", 512), ("maskable-512.png", 512)):
        data = (DASH / "icons" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert int.from_bytes(data[16:20], "big") == size


def test_service_worker_precaches_existing_files():
    sw = (DASH / "sw.js").read_text()
    block = re.search(r"var SHELL = \[(.*?)\];", sw, re.S).group(1)
    files = re.findall(r'"([^"]+)"', block)
    assert "index.html" in files
    for f in files:
        assert (DASH / f).exists() or f == "./", f
    assert "/data/" in sw  # results are fetched network-first


def test_html_is_mobile_first_and_links_resolve():
    html = (DASH / "index.html").read_text()
    assert 'name="viewport"' in html and "width=device-width" in html
    assert 'rel="manifest"' in html
    for ref in re.findall(r'(?:href|src)="([^"#:]+)"', html):
        assert (DASH / ref).exists(), ref


def test_css_has_narrow_screen_layout():
    css = (DASH / "style.css").read_text()
    assert "minmax(280px" in css  # one column fits a 360px phone with 16px padding
    assert "@media (min-width" in css and "prefers-color-scheme" in css


def test_app_never_injects_html():
    js = (DASH / "app.js").read_text()
    assert "innerHTML" not in js and "document.write" not in js  # job text comes from remote pages


def test_replin_manifest_matches_mcp_tools():
    from cronbot.mcp_server import TOOLS

    m = json.loads((ROOT / "replin.manifest.json").read_text())
    assert [t["name"] for t in m["tools"]] == [t["name"] for t in TOOLS]
    assert m["command"] == "python" and m["args"] == ["-m", "cronbot", "mcp"]


def test_eula_and_license_present():
    eula = (ROOT / "EULA.md").read_text()
    assert "Cronbot" in eula and "{{NAME}}" not in eula
    assert "MIT" in (ROOT / "LICENSE").read_text()
