"""CV envanterini yükleme ve ilana göre madde seçimi.

İlana özel CV = envanterdeki onaylı maddelerin seçimi ve sıralaması. Burada
hiçbir cümle üretilmez; dışarıdan (ör. Claude/MCP) gelen seçimler de yalnızca
envanterdeki kimliklerle ifade edilir ve doğrulanır.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.ats.engine import extract_skills, fold, load_skills, specific_skills, surface_forms

DEFAULT_INVENTORY = Path("data/profile/cv_inventory.yaml")


class InventoryError(ValueError):
    pass


def _t(value, lang: str) -> str | None:
    """{tr:..., en:...} ya da düz metin; dil yoksa None."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if "text" in value and isinstance(value["text"], (str, dict)):
            return _t(value["text"], lang)
        return value.get(lang)
    return str(value)


def load_inventory(path: Path | str = DEFAULT_INVENTORY) -> dict:
    path = Path(path)
    if not path.exists():
        raise InventoryError(
            f"CV envanteri bulunamadı: {path}. app/cv/cv_inventory.example.yaml "
            "dosyasını bu konuma kopyalayıp doldurun."
        )
    inv = yaml.safe_load(path.read_text(encoding="utf-8"))
    known = set(load_skills())
    for bullet in all_bullets(inv):
        unknown = set(bullet.get("skills", [])) - known
        if unknown:
            raise InventoryError(f"{bullet['id']}: bilinmeyen beceri anahtarı {sorted(unknown)}")
    return inv


def all_bullets(inv: dict) -> list[dict]:
    out = []
    for section in ("experience", "projects"):
        for entry in inv.get(section, []):
            out.extend(entry.get("bullets", []))
    return out


def inventory_text(inv: dict) -> str:
    """Envanterdeki tüm onaylı metin (iki dil): adayın gerçekten sahip olduğu
    becerileri çıkarmak için."""
    parts: list[str] = []

    def walk(node):
        if isinstance(node, str):
            parts.append(node)
        elif isinstance(node, dict):
            for key, value in node.items():
                if key in ("id", "url", "priority", "max_bullets", "extra"):
                    continue
                if key == "skills" and "id" in node:
                    continue  # madde/proje etiketleri (ör. [java, kafka]) metin değil
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk({k: v for k, v in inv.items() if k != "person"})
    return "\n".join(parts)


def inventory_skills(inv: dict) -> set[str]:
    skills = extract_skills(inventory_text(inv))
    for bullet in all_bullets(inv):
        skills |= set(bullet.get("skills", []))
    for project in inv.get("projects", []):
        skills |= set(project.get("skills", []))
    return skills


# --- Seçim ------------------------------------------------------------------


@dataclass
class Entry:
    title: str
    dates: str = ""
    subtitle: str = ""
    link: str = ""
    bullets: list[tuple[str, str]] = field(default_factory=list)  # (id, text)


@dataclass
class CvDocument:
    lang: str
    person: dict
    headline: str
    summary: str
    education: list[Entry]
    experience: list[Entry]
    projects: list[Entry]
    other_projects: list[str]
    skills: list[tuple[str, list[str]]]
    extras: list[tuple[str, str, str]]  # (label, text, url)
    selection: dict  # hangi maddeler seçildi (izlenebilirlik için)

    def section_titles(self) -> dict[str, str]:
        if self.lang == "tr":
            return {"summary": "Özet", "education": "Eğitim", "experience": "Deneyim",
                    "projects": "Projeler", "skills": "Yetenekler ve Sertifikalar",
                    "other": "Diğer"}
        return {"summary": "Summary", "education": "Education", "experience": "Experience",
                "projects": "Projects", "skills": "Skills & Certifications", "other": "Other"}

    def to_text(self) -> str:
        """ATS'nin göreceği düz metin (PDF'ten çıkarılanla aynı içerik)."""
        t = self.section_titles()
        p = self.person
        lines = [p["name"], self.headline,
                 " | ".join([p["email"], p["phone"], p["location"], p.get("website", "")]),
                 " | ".join(f"{link['label']}: {link['text']}" for link in p.get("links", [])),
                 _t(p.get("availability"), self.lang) or "",
                 t["summary"], self.summary, t["education"]]
        for e in self.education:
            lines.append(f"{e.title} {e.dates}")
        lines.append(t["experience"])
        for e in self.experience:
            lines += [f"{e.title} {e.dates}", e.link] + [b for _, b in e.bullets]
        lines.append(t["projects"])
        for e in self.projects:
            lines += [f"{e.title} {e.dates}", e.subtitle] + [b for _, b in e.bullets]
        if self.other_projects:
            lines.append(f"{t['other']}: " + " · ".join(self.other_projects))
        lines.append(t["skills"])
        for name, items in self.skills:
            lines.append(f"{name}: " + ", ".join(items))
        for label, text, _url in self.extras:
            lines.append(f"{label}: {text}")
        return "\n".join(line for line in lines if line)


def _relevance(skill_keys, job_skills: set[str]) -> float:
    skills = load_skills()
    return sum(skills[k].weight for k in set(skill_keys) & job_skills if k in skills)


def _bullet_text(bullet: dict, lang: str, job_skills: set[str]) -> str | None:
    if lang == "en":
        for skill_key, text in (bullet.get("en_variants") or {}).items():
            if skill_key in job_skills:
                return text
    return bullet.get(lang) or bullet.get("en" if lang == "tr" else "tr")


def _skill_item_text(item, lang: str) -> tuple[str, bool]:
    if isinstance(item, str):
        return item, False
    text = item.get("text") if isinstance(item.get("text"), str) else _t(item, lang)
    return text or "", bool(item.get("extra"))


def tailor(
    inv: dict,
    job_text: str = "",
    lang: str = "tr",
    job_skills: set[str] | None = None,
    overrides: dict | None = None,
    budget_trim: int = 0,
) -> CvDocument:
    """Envanterden ilana özel CV belgesi kurar.

    `overrides` (Claude/MCP'den): {"headline": id, "summary": id,
    "bullets": [id, ...], "projects": [id, ...]}. Bilinmeyen id hata verir.
    `budget_trim`: sayfaya sığmazsa en az ilgili kaç opsiyonel maddenin
    atılacağı (render döngüsü artırır).
    """
    job_skills = job_skills if job_skills is not None else extract_skills(job_text)
    overrides = overrides or {}
    _validate_overrides(inv, overrides)
    selection: dict = {"headline": None, "summary": None, "bullets": [], "projects": []}

    def pick(options: list[dict], override_key: str) -> dict:
        if overrides.get(override_key):
            return next(o for o in options if o["id"] == overrides[override_key])
        usable = [o for o in options if _t(o["text"], lang)]
        default = usable[0]
        best = max(usable, key=lambda o: _relevance(o.get("skills", []), job_skills))
        # Varsayılanı ancak belirgin şekilde daha ilgili bir seçenek varsa değiştir.
        gain = _relevance(best.get("skills", []), job_skills) - _relevance(default.get("skills", []), job_skills)
        return best if gain >= 2 else default

    headline = pick(inv["headlines"], "headline")
    summary = pick(inv["summaries"], "summary")
    selection["headline"], selection["summary"] = headline["id"], summary["id"]

    # Opsiyonel maddeleri ilgisine göre sırala; budget_trim kadarını at.
    forced = set(overrides.get("bullets") or [])
    optional: list[tuple[float, str]] = []
    for entry in inv.get("experience", []) + inv.get("projects", []):
        for b in entry.get("bullets", []):
            prio = b.get("priority", entry.get("priority", 2))
            rel = _relevance(b.get("skills", []), job_skills)
            if b["id"] not in forced and prio >= 2:
                optional.append((rel - prio, b["id"]))
    optional.sort()
    dropped = {bid for _, bid in optional[:budget_trim]}

    def keep(b: dict, entry_prio: int) -> bool:
        if forced:
            return b["id"] in forced
        if b["id"] in dropped:
            return False
        if not job_skills:
            return True  # İlan yoksa temel CV: tüm maddeler (CV.pdf ile aynı).
        prio = b.get("priority", entry_prio)
        return prio <= 2 or _relevance(b.get("skills", []), job_skills) > 0

    experience = []
    for exp in inv.get("experience", []):
        chosen = [b for b in exp["bullets"] if keep(b, 2)]
        chosen = chosen[: exp.get("max_bullets", len(chosen))]
        selection["bullets"] += [b["id"] for b in chosen]
        experience.append(Entry(title=_t(exp["title"], lang), dates=_t(exp.get("dates"), lang) or "",
                                link=exp.get("link", ""),
                                bullets=[(b["id"], _bullet_text(b, lang, job_skills)) for b in chosen]))

    # Projeler: öncelik 1 olanlar + ilgili olanlar ayrıntılı, kalanlar "Diğer".
    def project_rel(p: dict) -> float:
        keys = set(p.get("skills", []))
        for b in p.get("bullets", []):
            keys |= set(b.get("skills", []))
        return _relevance(keys, job_skills)

    projects_all = inv.get("projects", [])
    if overrides.get("projects"):
        detailed_ids = list(overrides["projects"])
    else:
        ranked = sorted(
            (p for p in projects_all if p.get("bullets")),
            key=lambda p: (p.get("priority", 2) > 1, -project_rel(p), p.get("priority", 2)),
        )
        detailed_ids = [p["id"] for p in ranked
                        if p.get("priority", 2) == 1 or project_rel(p) >= 2][:4]
        if len(detailed_ids) < 3:
            detailed_ids += [p["id"] for p in ranked if p["id"] not in detailed_ids][: 3 - len(detailed_ids)]
        # Sayfaya sığmıyorsa önce en az ilgili ayrıntılı projeyi "Diğer"e indir.
        while budget_trim > len(optional) and len(detailed_ids) > 2:
            detailed_ids.pop()
            budget_trim -= 1
        # En ilgili proje üstte; eşitlikte envanterdeki sıra korunur.
        order = {p["id"]: i for i, p in enumerate(projects_all)}
        detailed_ids.sort(key=lambda pid: (-project_rel(next(p for p in projects_all if p["id"] == pid)),
                                           order[pid]))
    by_id = {p["id"]: p for p in projects_all}
    projects = []
    for pid in detailed_ids:
        p = by_id[pid]
        chosen = [b for b in p.get("bullets", []) if keep(b, p.get("priority", 2))] or p["bullets"][:1]
        selection["bullets"] += [b["id"] for b in chosen]
        projects.append(Entry(title=_t(p["title"], lang), dates=_t(p.get("dates"), lang) or "",
                              subtitle=_t(p.get("subtitle"), lang) or "",
                              bullets=[(b["id"], _bullet_text(b, lang, job_skills)) for b in chosen]))
    selection["projects"] = detailed_ids
    other = [_t(p["short"], lang) for p in projects_all if p["id"] not in detailed_ids and p.get("short")]

    # Beceriler: ilanla eşleşenler öne, "extra" olanlar sadece eşleşirse.
    surface = surface_forms(job_text) if job_text else {}
    inv_folded = fold(inventory_text(inv))
    skill_groups = []
    for group in inv.get("skills", []):
        matched, rest = [], []
        for item in group["items"]:
            text, extra = _skill_item_text(item, lang)
            keys = specific_skills(text)
            hit = bool(keys & job_skills)
            if extra and not hit:
                continue
            if hit:
                # İlan CV'de hiç geçmeyen bir yazım kullanıyorsa (ör. "Golang")
                # ATS kelime eşleşmesi için parantezle ekle: "Go (Golang)".
                for key in sorted(keys & job_skills):
                    form = (surface.get(key) or "").strip()
                    if form and len(form) <= 20 and fold(form) not in inv_folded:
                        text = f"{text} ({form})"
                        break
                matched.append(text)
            else:
                rest.append(text)
        skill_groups.append((_t(group["name"], lang), matched + rest))

    extras = [(_t(x["label"], lang), _t(x["text"], lang), x.get("url", "")) for x in inv.get("extras", [])]

    return CvDocument(
        lang=lang,
        person=inv["person"],
        headline=_t(headline["text"], lang),
        summary=_t(summary["text"], lang),
        education=[Entry(title=_t(e["school"], lang), dates=_t(e["dates"], lang))
                   for e in inv.get("education", [])],
        experience=experience,
        projects=projects,
        other_projects=other,
        skills=skill_groups,
        extras=extras,
        selection=selection,
    )


def _validate_overrides(inv: dict, overrides: dict) -> None:
    ids = {
        "headline": {h["id"] for h in inv.get("headlines", [])},
        "summary": {s["id"] for s in inv.get("summaries", [])},
        "bullets": {b["id"] for b in all_bullets(inv)},
        "projects": {p["id"] for p in inv.get("projects", [])},
    }
    for key in ("headline", "summary"):
        if overrides.get(key) and overrides[key] not in ids[key]:
            raise InventoryError(f"Envanterde olmayan {key}: {overrides[key]}")
    for key in ("bullets", "projects"):
        unknown = set(overrides.get(key) or []) - ids[key]
        if unknown:
            raise InventoryError(f"Envanterde olmayan {key}: {sorted(unknown)}")
