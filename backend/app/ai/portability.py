"""Dışa/içe aktarma bölümleri: Arama Profili, Hayat Belgesi (belgeler ve
öneriler) ve sağlayıcı kayıtları. Sırlar ve sır adları asla aktarılmaz.
Sağlayıcılar içe aktarılınca anahtarsız ve "untested" olarak gelir; kullanıcı
anahtarını yeniden girer."""

from __future__ import annotations

import json

from app.platform.db import connect


def _dump(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2).encode()


def export_profile() -> dict[str, bytes]:
    from app.ai.search_profile import get_profile

    return {"arama_profili.md": get_profile()["text"].encode()}


def import_profile(files: dict[str, bytes]) -> int:
    from app.ai.search_profile import set_profile

    data = files.get("arama_profili.md")
    if data is None:
        return 0
    set_profile(data.decode("utf-8"))
    return 1


def export_knowledge() -> dict[str, bytes]:
    from app.knowledge import store

    store.init()
    with connect() as c:
        docs = [dict(r) for r in c.execute(
            "SELECT filename, kind, size, content, created_at FROM knowledge_docs ORDER BY id")]
        sugs = [dict(r) for r in c.execute(
            "SELECT source_url, text, evidence, status, created_at FROM knowledge_suggestions "
            "ORDER BY id")]
    return {"documents.json": _dump(docs), "suggestions.json": _dump(sugs)}


def import_knowledge(files: dict[str, bytes]) -> int:
    from app.knowledge import store

    store.init()
    n = 0
    with connect() as c:
        existing = {(r["filename"], r["content"]) for r in
                    c.execute("SELECT filename, content FROM knowledge_docs")}
        for d in json.loads(files.get("documents.json", b"[]")):
            if not d.get("content") or (d.get("filename"), d["content"]) in existing:
                continue
            cur = c.execute("INSERT INTO knowledge_docs (filename, kind, size, content, created_at)"
                            " VALUES (?,?,?,?,?)",
                            (d.get("filename") or "belge.md", d.get("kind") or "md",
                             d.get("size") or len(d["content"].encode()), d["content"],
                             d.get("created_at") or store._now()))
            store._index(c, cur.lastrowid, d["content"])
            n += 1
        seen = {(r["source_url"], r["text"]) for r in
                c.execute("SELECT source_url, text FROM knowledge_suggestions")}
        for s in json.loads(files.get("suggestions.json", b"[]")):
            if not s.get("text") or (s.get("source_url"), s["text"]) in seen:
                continue
            status = s.get("status") if s.get("status") in ("pending", "accepted", "rejected") \
                else "pending"
            c.execute("INSERT INTO knowledge_suggestions (source_url, text, evidence, status, "
                      "created_at) VALUES (?,?,?,?,?)",
                      (s.get("source_url") or "", s["text"], s.get("evidence") or "", status,
                       s.get("created_at") or store._now()))
            n += 1
    return n


def export_providers() -> dict[str, bytes]:
    from app.ai.providers import registry

    registry.init()
    with connect() as c:  # sır kasasına dokunmadan, yalnızca sırsız alanlar
        recs = [dict(r) for r in c.execute(
            "SELECT type, mode, label, model FROM ai_providers ORDER BY created_at")]
    return {"providers.json": _dump(recs)}


def import_providers(files: dict[str, bytes]) -> int:
    from app.ai.providers import registry

    registry.init()
    reg = registry.get_registry()
    with connect() as c:
        have = {(r["type"], r["mode"], r["label"]) for r in
                c.execute("SELECT type, mode, label FROM ai_providers")}
    n = 0
    for p in json.loads(files.get("providers.json", b"[]")):
        key = (p.get("type"), p.get("mode"), p.get("label"))
        if key in have:
            continue
        try:
            reg.add_record(p["type"], p["mode"], p.get("label") or "", p.get("model"))
            n += 1
        except (KeyError, ValueError):
            continue
    return n


def register() -> None:
    from app.platform.portability import register_section

    register_section("arama_profili", export_profile, import_profile)
    register_section("hayat_belgesi", export_knowledge, import_knowledge)
    register_section("ai_saglayicilar", export_providers, import_providers)
