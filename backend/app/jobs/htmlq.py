"""Küçük, bağımlılıksız HTML ağacı (stdlib). Ayrıştırıcılar ağsız test edilebilsin diye."""

from __future__ import annotations

import re
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
        "track", "wbr"}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "data")

    def __init__(self, tag: str, attrs: dict | None = None, parent: "Node | None" = None,
                 data: str = ""):
        self.tag, self.attrs, self.parent, self.data = tag, attrs or {}, parent, data
        self.children: list[Node] = []

    @property
    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def get(self, name: str, default: str = "") -> str:
        return self.attrs.get(name) or default

    def iter(self):
        for c in self.children:
            yield c
            yield from c.iter()

    def text(self, sep: str = " ") -> str:
        parts = []
        for n in self.iter():
            if n.tag == "#text":
                parts.append(n.data)
        return re.sub(r"\s+", " ", sep.join(parts)).strip()

    def find_all(self, tag: str | None = None, cls: str | None = None, **attrs) -> list["Node"]:
        """`attrs` değeri: tam eşleşme ya da `re.Pattern` (arama). `cls` boşlukla çoklu olabilir."""
        want = set(cls.split()) if cls else set()
        out = []
        for n in self.iter():
            if n.tag == "#text" or (tag and n.tag != tag):
                continue
            if want and not want <= n.classes:
                continue
            ok = True
            for k, v in attrs.items():
                k = k.rstrip("_").replace("_", "-")
                val = n.attrs.get(k)
                if val is None or (v.search(val) is None if hasattr(v, "search") else val != v):
                    ok = False
                    break
            if ok:
                out.append(n)
        return out

    def find(self, tag: str | None = None, cls: str | None = None, **attrs) -> "Node | None":
        r = self.find_all(tag, cls, **attrs)
        return r[0] if r else None


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.children.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, {k: (v or "") for k, v in attrs}, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        if self.cur.tag in ("script", "style"):
            self.cur.children.append(Node("#raw", parent=self.cur, data=data))
        else:
            self.cur.children.append(Node("#text", parent=self.cur, data=data))


def parse_html(markup: str) -> Node:
    b = _Builder()
    b.feed(markup or "")
    b.close()
    return b.root


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def to_html(node: Node) -> str:
    """Düğümü yeniden HTML'e çevirir (fixture üretmek/hata ayıklamak için)."""
    if node.tag == "#text":
        return _esc(node.data)
    if node.tag == "#raw":
        return node.data
    if node.tag == "#root":
        return "".join(to_html(c) for c in node.children)
    attrs = "".join(f' {k}="{v.replace(chr(34), "&quot;")}"' for k, v in node.attrs.items())
    if node.tag in VOID:
        return f"<{node.tag}{attrs}>"
    return f"<{node.tag}{attrs}>" + "".join(to_html(c) for c in node.children) + f"</{node.tag}>"
