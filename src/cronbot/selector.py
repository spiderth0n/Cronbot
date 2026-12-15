"""A small CSS selector engine over html.parser (no third-party dependency).

Supported: tag, *, #id, .class, [attr], [attr=v] (also ~= ^= $= *=), compound selectors,
descendant (space) and child (>) combinators.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

VOID = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr",
}
SKIP_TEXT = {"script", "style", "noscript", "template"}


class SelectorError(ValueError):
    pass


class Node:
    def __init__(self, tag: str, attrs: dict[str, str], parent: Node | None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children: list[Node | str] = []

    def text(self) -> str:
        if self.tag in SKIP_TEXT:
            return ""
        parts = [c if isinstance(c, str) else c.text() for c in self.children]
        return re.sub(r"\s+", " ", " ".join(parts)).strip()

    def iter(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.iter()


class _Builder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, None)
        self.stack = [self.root]

    def _make(self, tag: str, attrs) -> Node:
        node = Node(tag, {k: (v or "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)
        return node

    def handle_starttag(self, tag, attrs):
        node = self._make(tag, attrs)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self._make(tag, attrs)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse_html(html: str) -> Node:
    builder = _Builder()
    builder.feed(html)
    builder.close()
    return builder.root


@dataclass
class Compound:
    tag: str | None = None
    id: str | None = None
    classes: list[str] = field(default_factory=list)
    attrs: list[tuple[str, str | None, str]] = field(default_factory=list)

    def matches(self, node: Node) -> bool:
        if self.tag not in (None, "*") and node.tag != self.tag:
            return False
        if self.id is not None and node.attrs.get("id") != self.id:
            return False
        if self.classes:
            have = node.attrs.get("class", "").split()
            if any(c not in have for c in self.classes):
                return False
        for name, op, val in self.attrs:
            if name not in node.attrs:
                return False
            actual = node.attrs[name]
            if op == "=" and actual != val:
                return False
            if op == "~=" and val not in actual.split():
                return False
            if op == "^=" and not actual.startswith(val):
                return False
            if op == "$=" and not actual.endswith(val):
                return False
            if op == "*=" and val not in actual:
                return False
        return True


_TAG = re.compile(r"\*|[A-Za-z][\w-]*")
_SIMPLE = re.compile(
    r"""\#(?P<id>[\w-]+)|\.(?P<cls>[\w-]+)"""
    r"""|\[\s*(?P<an>[\w:-]+)\s*(?:(?P<op>[~^$*]?=)\s*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\]\s]+)))?\s*\]"""
)


def _split(selector: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth, quote = 0, None

    def flush() -> None:
        if buf:
            parts.append("".join(buf))
            buf.clear()

    for ch in selector.strip():
        if quote:
            buf.append(ch)
            quote = None if ch == quote else quote
            continue
        if ch in "\"'":
            quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if depth == 0 and ch == ">":
            flush()
            parts.append(">")
        elif depth == 0 and ch.isspace():
            flush()
        else:
            buf.append(ch)
    flush()
    return parts


def _compound(text: str) -> Compound:
    c = Compound()
    pos = 0
    m = _TAG.match(text)
    if m:
        c.tag = m.group(0).lower()
        pos = m.end()
    while pos < len(text):
        m = _SIMPLE.match(text, pos)
        if not m:
            raise SelectorError("unsupported selector syntax near " + repr(text[pos:]))
        if m.group("id"):
            c.id = m.group("id")
        elif m.group("cls"):
            c.classes.append(m.group("cls"))
        else:
            val = next((v for v in (m.group("dq"), m.group("sq"), m.group("bare")) if v is not None), "")
            c.attrs.append((m.group("an"), m.group("op"), val))
        pos = m.end()
    if pos == 0:
        raise SelectorError("empty selector")
    return c


def compile_selector(selector: str) -> list[tuple[str, Compound]]:
    """Return [(combinator, compound), ...]; the first combinator is unused."""
    parts = _split(selector)
    if not parts or parts[0] == ">" or parts[-1] == ">":
        raise SelectorError("invalid selector: " + repr(selector))
    out: list[tuple[str, Compound]] = []
    comb = " "
    for part in parts:
        if part == ">":
            comb = ">"
            continue
        out.append((comb, _compound(part)))
        comb = " "
    return out


def _match(node: Node, chain: list[tuple[str, Compound]], idx: int) -> bool:
    if not chain[idx][1].matches(node):
        return False
    if idx == 0:
        return True
    parent = node.parent
    if chain[idx][0] == ">":
        return parent is not None and parent.tag != "#root" and _match(parent, chain, idx - 1)
    while parent is not None and parent.tag != "#root":
        if _match(parent, chain, idx - 1):
            return True
        parent = parent.parent
    return False


def select(root: Node, selector: str) -> list[Node]:
    chain = compile_selector(selector)
    return [n for n in root.iter() if _match(n, chain, len(chain) - 1)]


def select_first_text(html: str, selector: str, attribute: str | None = None) -> str | None:
    """Text (or attribute value) of the first element matching selector, or None."""
    nodes = select(parse_html(html), selector)
    if not nodes:
        return None
    if attribute:
        return nodes[0].attrs.get(attribute)
    return nodes[0].text()
