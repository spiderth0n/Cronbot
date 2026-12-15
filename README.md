# Cronbot

A serverless scheduled robot. Define jobs in `jobs.yaml`; **GitHub Actions cron** runs them, writes results to `data/` and `data/status.json`, and publishes a **responsive, installable PWA dashboard** to GitHub Pages. No server, no database.

| Job type | What it does |
|----------|--------------|
| `http` | Uptime check: status code, body text, max latency |
| `watch` | Page/price change watcher using a CSS selector or a regex, with change detection |
| `rss` | RSS/Atom digest written to Markdown, flagging new items |
| `backup` | Snapshot a JSON URL; saves only when it changed and keeps the last N |

It also ships a CLI (`cronbot run`, `cronbot add`) and an **MCP server** (`list_jobs`, `add_job`, `run_job`, `get_status`) so AI clients can manage it. [Replin](https://github.com/spiderth0n/Replin) can package that server for desktop and mobile.

## Quick start

```bash
make install            # venv + pip install -e ".[dev]"
make test               # ruff + pytest (fully offline: the network is mocked)
make demo               # run every job once (needs internet) and build demo-site/
.venv/bin/cronbot run   # run only the jobs that are due
make run                # run due jobs, build the dashboard, serve http://localhost:8000
```

Python 3.11+. The only runtime dependency is PyYAML.

### Running it on GitHub

1. Use this repo (or fork it) and edit `jobs.yaml`.
2. **Settings > Pages > Build and deployment > Source: GitHub Actions** (one time).
3. The `cronbot` workflow runs every 15 minutes (`*/15 * * * *`), plus on demand from the Actions tab and when `jobs.yaml` changes. Each run executes the jobs that are due, commits changes under `data/`, and deploys the dashboard to `https://<user>.github.io/Cronbot/`.

Each job has its own `every` interval; the workflow only fires the ones that are due. Note that GitHub cron is best-effort and can run late, and scheduled workflows pause after 60 days without repo activity in public repos. Because results are committed, a busy schedule adds commits; lengthen the cron or the intervals if you do not want that.

## jobs.yaml

```yaml
jobs:
  - name: example-uptime        # lowercase letters, digits, - and _
    type: http
    every: 15m                  # 1m minimum; units m, h, d (default 1h)
    url: https://example.com
    expect_status: 200          # optional; default is any status below 400
    contains: Example Domain    # optional body text
    max_latency_ms: 2000        # optional
  - name: price
    type: watch
    url: https://shop.example/item/1
    selector: ".price"          # or: regex: 'Price:\s*(\d+\.\d+)'
    attribute: content          # optional, with selector
  - name: news
    type: rss
    url: https://github.blog/feed/
    limit: 10
  - name: api-backup
    type: backup
    url: https://api.github.com/repos/spiderth0n/Cronbot
    keep: 7
```

Common keys: `name`, `type`, `every`, `enabled` (false to pause), `description`. Unknown keys are rejected so typos are caught. Optional `timeout` (seconds) applies to every type; `http` also accepts `method` (GET or HEAD).
Selectors support tags, `#id`, `.class`, `[attr]`, `[attr=v]` (also `~= ^= $= *=`), compound selectors, and the descendant and `>` combinators.

## CLI

```bash
cronbot run                    # jobs that are due
cronbot run --all              # everything now
cronbot run example-uptime     # specific job(s), ignoring schedule
cronbot run --strict           # exit 1 if any job failed
cronbot add price --type watch --url https://shop.example/1 --selector .price --every 30m
cronbot list                   # jobs with last result
cronbot status                 # rewrite data/status.json
cronbot site --out site --serve 8000
cronbot mcp                    # MCP server on stdio
```

Global options `--jobs jobs.yaml` and `--data data` go before the command. `cronbot add` rewrites `jobs.yaml` (comments are not preserved).

## Output layout

```
data/
  status.json                 # dashboard feed: totals + per-job state, last run, history
  <job>/latest.json           # last result
  <job>/history.jsonl         # last 200 runs
  <job>/state.json            # internal state (last value, seen items); not published
  <job>/digest.md, items.json # rss
  <job>/backups/<time>.json   # backup
```

## Desktop and mobile usage

The dashboard is a static PWA in `src/cronbot/dashboard/`: mobile-first CSS (single column at 360px, grid on desktop), dark mode, a web manifest with icons, and a service worker that caches the app shell and serves the last results when offline.

- **Desktop:** open the Pages URL and use the browser's *Install* button (Chrome, Edge) or the in-page Install button.
- **Android:** open the URL in Chrome > menu > *Install app*.
- **iOS:** open the URL in Safari > Share > *Add to Home Screen*.
- **Claude Desktop / MCP clients:** use the MCP server (below).

## MCP server

`python -m cronbot mcp` speaks newline-delimited JSON-RPC over stdio (`initialize`, `tools/list`, `tools/call`).

| Tool | Purpose |
|------|---------|
| `list_jobs` | Jobs with schedule and last result |
| `add_job` | Validate and append a job to `jobs.yaml` |
| `run_job` | Run one job now and refresh `status.json` |
| `get_status` | Totals and per-job state |

Paths come from `CRONBOT_JOBS` and `CRONBOT_DATA` (defaults `jobs.yaml`, `data`). Claude Desktop config example:

```json
{ "mcpServers": { "cronbot": { "command": "python", "args": ["-m", "cronbot", "mcp"],
  "env": { "CRONBOT_JOBS": "/path/to/jobs.yaml", "CRONBOT_DATA": "/path/to/data" } } } }
```

## Replin: package Cronbot for desktop and mobile

[Replin](https://github.com/spiderth0n/Replin) turns an MCP server into a plugin for Claude Desktop, generic MCP clients, Android and iOS. This repo includes `replin.manifest.json` (the four tools above).

```bash
pip install git+https://github.com/spiderth0n/Replin   # or use a local Replin checkout
pip install .                                          # installs the cronbot command's module

replin convert replin.manifest.json claude_desktop --out dist
replin convert replin.manifest.json generic_mcp    --out dist
replin convert replin.manifest.json android_shell  --out dist
replin convert replin.manifest.json ios_shell      --out dist

# or handshake with the live server instead of the static manifest
replin convert "python -m cronbot mcp" claude_desktop --out dist
replin inspect "python -m cronbot mcp"
```

Outputs land in `dist/cronbot/<target>/`. The Android and iOS outputs are starter code that a host app must include; see the generated `INTEGRATION.md`. The MCP server needs Python and the `cronbot` package available where it runs, so on a phone the job runner is best used through the hosted dashboard.

## Architecture

```
jobs.yaml --> runner (is_due) --> job handlers --> net.fetch (only network call)
                                       |
                                       v
                       data/<job>/*  +  data/status.json
                                       |
                 +---------------------+----------------------+
                 v                                            v
   cronbot site --> GitHub Pages PWA                MCP server (stdio) <-- Replin / AI clients
```

- `config.py` validates `jobs.yaml`; `jobs.py` holds the four job types; `runner.py` decides what is due; `store.py` writes results atomically and builds `status.json`; `selector.py` is a small CSS selector engine; `net.py` is the only module that touches the network, which is why tests can mock it.
- A failing job never crashes a run; it becomes a result with `ok: false`.

## Security notes

- Jobs fetch whatever URLs you configure from the machine running Cronbot, including internal addresses if it can reach them. Review `jobs.yaml` changes and the `add_job` tool calls you approve.
- Only `http(s)` URLs are allowed. RSS feeds containing DTD/entity declarations are rejected. The dashboard renders remote text with `textContent`, never HTML.
- No secrets are needed; the workflow uses the built-in `GITHUB_TOKEN`. Do not put credentials in URLs in `jobs.yaml`: it is public in a public repo, and so is `data/`.

## License and EULA

- [LICENSE](LICENSE): MIT, which covers the source code.
- [EULA.md](EULA.md): terms for end users of packaged or hosted builds (for example plugins made with Replin or the hosted dashboard). It is a template and not legal advice.
