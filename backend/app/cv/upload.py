"""Kullanıcının mevcut CV.pdf'i: yükle, bilgi, dosya, sil (bkz. docs/api_contract.md "Mevcut CV").

Dosya `settings.CV_PATH` (kullanıcı başına `users/<id>/profile/cv.pdf`), bilgi yanında `cv.json`.
ATS temel puanı (`ats.base`, source cv_pdf) bu dosyadan hesaplanır; yükleme ve silme sonrası
kullanıcının ilanları yapay zekasız yeniden puanlanır. Kişisel veri (dosya adı, metin) log'a yazılmaz.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

logger = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024
router = APIRouter()
_locks: dict[str, asyncio.Lock] = {}


class CvError(ValueError):
    pass


def _paths() -> tuple[Path, Path]:
    from app.config import settings

    pdf = Path(settings.CV_PATH).expanduser()
    return pdf, pdf.with_name("cv.json")


def _safe_name(name: str) -> str:
    base = os.path.basename((name or "").replace("\\", "/")).strip()
    base = re.sub(r"[^\w.\- ()]+", "_", base)[:120]
    return base or "cv.pdf"


def pdf_text(data: bytes) -> str:
    from app.knowledge.store import KnowledgeError, extract_text

    try:
        return extract_text("cv.pdf", data)[1].strip()
    except KnowledgeError:
        raise CvError("PDF'ten metin çıkarılamadı. Taranmış (resim) PDF olabilir; "
                      "metin seçilebilen bir PDF yükleyin.") from None


def validate(data: bytes, content_type: str | None) -> str:
    if (content_type or "").split(";")[0].strip().lower() != "application/pdf":
        raise CvError("Yalnızca PDF dosyası yüklenebilir.")
    if len(data) > MAX_BYTES:
        raise CvError("Dosya 5 MB'tan büyük olamaz.")
    if not data.startswith(b"%PDF"):
        raise CvError("Dosya geçerli bir PDF değil.")
    return pdf_text(data)


def info() -> dict:
    from app.ats.engine import extract_skills
    from app.jobs.service import skill_labels

    pdf, meta_path = _paths()
    if not pdf.is_file():
        return {"present": False, "filename": None, "uploaded_at": None, "text_chars": 0, "skills": []}
    meta = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
    try:
        text = pdf_text(pdf.read_bytes())
    except CvError:
        text = ""
    return {
        "present": True,
        "filename": meta.get("filename") or "cv.pdf",
        "uploaded_at": meta.get("uploaded_at")
        or datetime.fromtimestamp(pdf.stat().st_mtime, timezone.utc).isoformat(),
        "text_chars": len(text),
        "skills": sorted(skill_labels(extract_skills(text, implied=False)), key=str.lower),
    }


def save(filename: str, data: bytes) -> None:
    pdf, meta_path = _paths()
    pdf.parent.mkdir(parents=True, exist_ok=True)
    tmp = pdf.with_suffix(".pdf.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, pdf)
    meta_path.write_text(json.dumps({"filename": _safe_name(filename),
                                     "uploaded_at": datetime.now(timezone.utc).isoformat()},
                                    ensure_ascii=False), encoding="utf-8")


def remove() -> bool:
    pdf, meta_path = _paths()
    existed = pdf.is_file()
    for p in (pdf, meta_path):
        p.unlink(missing_ok=True)
    return existed


async def rescore() -> int:
    """Kullanıcının ilanlarını yapay zekasız yeniden puanlar; aynı kullanıcı için sıralı."""
    from app.jobs.rescore import rescore_current_user
    from app.platform.tenancy import current

    lock = _locks.setdefault(str(current().id), asyncio.Lock())
    async with lock:
        report = await rescore_current_user(force=True)
    return int((report or {}).get("rescored") or 0)


@router.get("")
async def get_cv():
    return info()


@router.post("")
async def upload_cv(file: UploadFile = File(...)):
    data = await file.read(MAX_BYTES + 1)
    try:
        validate(data, file.content_type)
    except CvError as exc:
        raise HTTPException(400, str(exc)) from None
    save(file.filename or "cv.pdf", data)
    logger.info("CV yüklendi (%d bayt)", len(data))
    n = await rescore()
    return {**info(), "rescored": n}


@router.get("/file")
async def get_cv_file():
    pdf, _ = _paths()
    if not pdf.is_file():
        raise HTTPException(404, "Yüklenmiş CV yok.")
    return FileResponse(pdf, media_type="application/pdf", filename=info()["filename"])


@router.delete("")
async def delete_cv():
    if not remove():
        raise HTTPException(404, "Yüklenmiş CV yok.")
    n = await rescore()
    return {**info(), "rescored": n}
