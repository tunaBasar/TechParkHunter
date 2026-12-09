"""Hayat Belgesi deposu: belgeler, parçalar (FTS5) ve zenginleştirme önerileri."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone

from app.platform.db import connect

ALLOWED = {"md": "md", "markdown": "md", "txt": "txt", "pdf": "pdf"}
MAX_BYTES = 5 * 1024 * 1024
ACCEPTED_DOC = "onaylanan_eklemeler.md"
CHUNK_CHARS = 900

CREATE_SQL = [
    """CREATE TABLE IF NOT EXISTS knowledge_docs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT NOT NULL, kind TEXT NOT NULL,
        size INTEGER NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL)""",
    """CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_chunks USING fts5(
        text, doc_id UNINDEXED, chunk_no UNINDEXED, tokenize='unicode61 remove_diacritics 2')""",
    """CREATE TABLE IF NOT EXISTS knowledge_suggestions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, source_url TEXT NOT NULL, text TEXT NOT NULL,
        evidence TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL, decided_at TEXT)""",
]


class KnowledgeError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init(db_path: str | None = None) -> None:
    with connect(db_path) as c:
        for sql in CREATE_SQL:
            c.execute(sql)


def extract_text(filename: str, data: bytes) -> tuple[str, str]:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    kind = ALLOWED.get(ext)
    if not kind:
        raise KnowledgeError("Yalnızca .md, .txt ve .pdf dosyaları yüklenebilir")
    if len(data) > MAX_BYTES:
        raise KnowledgeError("Dosya 5 MB'tan büyük olamaz")
    if kind == "pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data))
            text = "\n\n".join((p.extract_text() or "") for p in reader.pages)
        except Exception:
            raise KnowledgeError("PDF okunamadı") from None
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise KnowledgeError("Dosyada okunabilir metin yok")
    return kind, text


def chunk_text(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Paragrafları sırayla birleştirip ~size karakterlik parçalar üretir."""
    chunks, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        while len(para) > size:  # çok uzun paragraf: satır/cümle sınırından böl
            cut = max(para.rfind("\n", 0, size), para.rfind(". ", 0, size))
            cut = cut + 1 if cut > size // 3 else size
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(para[:cut].strip())
            para = para[cut:].strip()
        if cur and len(cur) + len(para) + 2 > size:
            chunks.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        chunks.append(cur)
    return chunks


def _index(c, doc_id: int, text: str) -> None:
    c.execute("DELETE FROM knowledge_chunks WHERE doc_id=?", (doc_id,))
    for i, chunk in enumerate(chunk_text(text)):
        c.execute("INSERT INTO knowledge_chunks (text, doc_id, chunk_no) VALUES (?,?,?)",
                  (chunk, doc_id, i))


def add_document(filename: str, data: bytes, db_path: str | None = None) -> dict:
    kind, text = extract_text(filename, data)
    init(db_path)
    with connect(db_path) as c:
        cur = c.execute("INSERT INTO knowledge_docs (filename, kind, size, content, created_at) "
                        "VALUES (?,?,?,?,?)", (filename, kind, len(data), text, _now()))
        doc_id = cur.lastrowid
        _index(c, doc_id, text)
    return get_document(doc_id, db_path)


def get_document(doc_id: int, db_path: str | None = None) -> dict | None:
    init(db_path)
    with connect(db_path) as c:
        r = c.execute("SELECT id, filename, kind, size, created_at FROM knowledge_docs WHERE id=?",
                      (doc_id,)).fetchone()
    return dict(r) if r else None


def list_documents(db_path: str | None = None) -> list[dict]:
    init(db_path)
    with connect(db_path) as c:
        rows = c.execute("SELECT id, filename, kind, size, created_at FROM knowledge_docs "
                         "ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def delete_document(doc_id: int, db_path: str | None = None) -> bool:
    init(db_path)
    with connect(db_path) as c:
        cur = c.execute("DELETE FROM knowledge_docs WHERE id=?", (doc_id,))
        c.execute("DELETE FROM knowledge_chunks WHERE doc_id=?", (doc_id,))
    return cur.rowcount > 0


def corpus(db_path: str | None = None) -> str:
    """Tüm Hayat Belgesi metni (doğrulayıcının tek kaynağı)."""
    init(db_path)
    with connect(db_path) as c:
        rows = c.execute("SELECT content FROM knowledge_docs ORDER BY id").fetchall()
    return "\n\n".join(r["content"] for r in rows)


def full_text(max_chars: int = 30000, db_path: str | None = None) -> str:
    """Bütün belgeler, sabit sırayla (id). Toplam sınırı aşarsa ilk belgeler alınır, sığmayan ilk
    belge sınıra kadar kesilir; seçim ilana göre değişmez."""
    init(db_path)
    with connect(db_path) as c:
        rows = c.execute("SELECT filename, content FROM knowledge_docs ORDER BY id").fetchall()
    out, used = [], 0
    for r in rows:
        block = f"[{r['filename']}]\n{r['content'].strip()}"
        room = max_chars - used
        if room <= 0:
            break
        if len(block) > room:
            out.append(block[:room])
            break
        out.append(block)
        used += len(block) + 2
    return "\n\n".join(out)


def _fts_query(text: str) -> str:
    words = {w.lower() for w in re.findall(r"[\wçğıöşüÇĞİÖŞÜ+#.]{3,}", text)}
    words = {w.strip(".") for w in words if w.strip(".")}
    return " OR ".join(f'"{w.replace(chr(34), "")}"' for w in sorted(words)[:60])


def search(query: str, limit: int = 8, db_path: str | None = None) -> list[dict]:
    init(db_path)
    q = _fts_query(query)
    if not q:
        return []
    with connect(db_path) as c:
        rows = c.execute(
            "SELECT k.text, k.doc_id, k.chunk_no, d.filename FROM knowledge_chunks k "
            "JOIN knowledge_docs d ON d.id = k.doc_id WHERE knowledge_chunks MATCH ? "
            "ORDER BY bm25(knowledge_chunks) LIMIT ?", (q, limit)).fetchall()
    return [dict(r) for r in rows]


# --- Öneriler -------------------------------------------------------------

def add_suggestion(source_url: str, text: str, evidence: str = "",
                   db_path: str | None = None) -> dict | None:
    init(db_path)
    with connect(db_path) as c:
        dup = c.execute("SELECT 1 FROM knowledge_suggestions WHERE text=? AND source_url=?",
                        (text, source_url)).fetchone()
        if dup:
            return None
        cur = c.execute("INSERT INTO knowledge_suggestions (source_url, text, evidence, created_at)"
                        " VALUES (?,?,?,?)", (source_url, text, evidence, _now()))
    return get_suggestion(cur.lastrowid, db_path)


def get_suggestion(sid: int, db_path: str | None = None) -> dict | None:
    init(db_path)
    with connect(db_path) as c:
        r = c.execute("SELECT id, source_url, text, evidence, status, created_at "
                      "FROM knowledge_suggestions WHERE id=?", (sid,)).fetchone()
    return dict(r) if r else None


def list_suggestions(status: str | None = None, db_path: str | None = None) -> list[dict]:
    init(db_path)
    sql = "SELECT id, source_url, text, evidence, status, created_at FROM knowledge_suggestions"
    args: tuple = ()
    if status:
        sql, args = sql + " WHERE status=?", (status,)
    with connect(db_path) as c:
        return [dict(r) for r in c.execute(sql + " ORDER BY id", args).fetchall()]


def decide_suggestion(sid: int, accept: bool, db_path: str | None = None) -> dict:
    s = get_suggestion(sid, db_path)
    if not s:
        raise KnowledgeError("Öneri bulunamadı")
    if s["status"] != "pending":
        raise KnowledgeError("Bu öneri zaten karara bağlanmış")
    with connect(db_path) as c:
        c.execute("UPDATE knowledge_suggestions SET status=?, decided_at=? WHERE id=?",
                  ("accepted" if accept else "rejected", _now(), sid))
        if accept:
            line = f"- {s['text']} (Kaynak: {s['source_url']})"
            r = c.execute("SELECT id, content FROM knowledge_docs WHERE filename=?",
                          (ACCEPTED_DOC,)).fetchone()
            if r:
                content = r["content"] + "\n" + line
                c.execute("UPDATE knowledge_docs SET content=?, size=? WHERE id=?",
                          (content, len(content.encode()), r["id"]))
                _index(c, r["id"], content)
            else:
                content = "# Onaylanan eklemeler\n\n" + line
                cur = c.execute("INSERT INTO knowledge_docs (filename, kind, size, content, "
                                "created_at) VALUES (?,?,?,?,?)",
                                (ACCEPTED_DOC, "md", len(content.encode()), content, _now()))
                _index(c, cur.lastrowid, content)
    return get_suggestion(sid, db_path)
