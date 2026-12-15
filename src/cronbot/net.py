"""The only module that touches the network. Tests monkeypatch `fetch`."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

USER_AGENT = "cronbot/0.1 (+https://github.com/spiderth0n/Cronbot)"
MAX_BYTES = 5_000_000


class FetchError(Exception):
    """Raised when a request cannot be completed (DNS, TLS, timeout, bad scheme)."""


@dataclass
class Response:
    status: int
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    elapsed_ms: int = 0
    url: str = ""

    def text(self) -> str:
        charset = "utf-8"
        ctype = self.headers.get("content-type", "")
        if "charset=" in ctype:
            charset = ctype.split("charset=", 1)[1].split(";")[0].strip() or "utf-8"
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


def fetch(
    url: str,
    *,
    method: str = "GET",
    timeout: float = 20.0,
    headers: dict[str, str] | None = None,
    max_bytes: int = MAX_BYTES,
) -> Response:
    """Perform one HTTP request. HTTP error statuses are returned, not raised."""
    if not url.lower().startswith(("http://", "https://")):
        raise FetchError("only http(s) URLs are allowed: " + url)
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT, **(headers or {})})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (scheme checked above)
            body = resp.read(max_bytes) if method != "HEAD" else b""
            status = resp.status
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            final = resp.geturl()
    except urllib.error.HTTPError as exc:
        body = exc.read(max_bytes) if method != "HEAD" else b""
        status, hdrs, final = exc.code, {k.lower(): v for k, v in exc.headers.items()}, url
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise FetchError(str(getattr(exc, "reason", exc))) from exc
    return Response(status, body, hdrs, int((time.monotonic() - start) * 1000), final)
