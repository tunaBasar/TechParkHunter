"""Kampanya e-posta şablonu. Yapay zeka kullanmaz (sağlayıcı sınırdayken de çalışır).

Bütün kişisel bilgiler kullanıcının Başvuran bilgilerinden, Hayat Belgesi becerilerinden,
Arama planından ve kampanya ayarlarından gelir; burada kimseye ait sabit cümle yoktur.
Parantez içi açıklama ve tire ile bağlanmış cümle kullanılmaz.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MAX_SKILLS = 6


class TemplateError(ValueError):
    pass


@dataclass
class Profile:
    name: str
    email: str = ""
    phone: str = ""
    linkedin: str = ""
    github: str = ""
    portfolio: str = ""
    role: str = ""
    current_company: str = ""
    university: str = ""
    degree: str = ""
    graduation_year: str = ""
    skills: list[str] = field(default_factory=list)
    cities_office: list[str] = field(default_factory=list)
    allow_remote: bool = False
    has_cv: bool = True


def load_profile(cfg: dict | None = None) -> Profile:
    from app.apply.applicant import full_name, get_applicant
    from app.campaign import config
    from app.jobs.search_plan import get_plan

    a = get_applicant()
    name = (a.get("cv_display_name") or "").strip() or full_name(a)
    if not name:
        raise TemplateError("Başvuran bilgilerinde ad soyad yok; önce Ben > Başvuran bilgileri'ni doldur.")
    cfg = cfg or config.effective()
    kws = get_plan().get("keywords") or []
    return Profile(name=name, email=a.get("email", ""), phone=a.get("phone", ""),
                   linkedin=a.get("linkedin", ""), github=a.get("github", ""), portfolio=a.get("portfolio", ""),
                   role=a.get("headline") or (kws[0] if kws else ""),
                   current_company=a.get("current_company", ""), university=a.get("university", ""),
                   degree=a.get("degree", ""), graduation_year=a.get("graduation_year", ""),
                   skills=config.life_skills()[:MAX_SKILLS], cities_office=list(cfg.get("cities_office") or []),
                   allow_remote=bool(cfg.get("allow_remote")))


def _join(xs: list[str]) -> str:
    xs = [x for x in xs if x]
    if len(xs) <= 1:
        return "".join(xs)
    return ", ".join(xs[:-1]) + " ve " + xs[-1]


def city_line(p: Profile, park_city: str) -> str:
    from app.campaign.textutil import fold_lower

    local = park_city and fold_lower(park_city) in {fold_lower(c) for c in p.cities_office}
    if local:
        return f"{park_city} için yerinde, hibrit ya da uzaktan çalışabilirim."
    if p.cities_office and p.allow_remote:
        return f"Uzaktan çalışmaya uygunum; yerinde çalışmayı {_join(p.cities_office)} için değerlendiriyorum."
    if p.allow_remote:
        return "Uzaktan çalışmaya uygunum."
    if p.cities_office:
        return f"Yerinde çalışmayı {_join(p.cities_office)} için değerlendiriyorum."
    return ""


def build(p: Profile, company_name: str, park_name: str, park_city: str = "") -> tuple[str, str]:
    """(konu, gövde)."""
    from app.ai.email_template_v2 import short_company_name

    short = short_company_name(company_name) or company_name
    role = p.role.strip()
    subject = f"{role} başvurusu - {p.name}" if role else f"İş başvurusu - {p.name}"
    intro = [f"Ben {p.name}."]
    edu = ", ".join(x for x in (p.university, p.degree) if x)
    if edu:
        intro.append(f"{edu} mezuniyet yılım {p.graduation_year}." if p.graduation_year else f"Eğitimim: {edu}.")
    intro.append(f"{park_name} firmalarına bakarken sizi gördüm." if park_name else "Firmanızı inceledim.")
    if role:
        intro.append(f"{role} alanında açık ya da yakında açılacak bir pozisyonunuz varsa değerlendirilmek isterim.")
    else:
        intro.append("Açık ya da yakında açılacak bir pozisyonunuz varsa değerlendirilmek isterim.")
    middle = []
    if p.current_company:
        middle.append(f"Şu an {p.current_company} şirketinde çalışıyorum.")
    if p.skills:
        middle.append(f"Çalıştığım teknolojiler: {', '.join(p.skills)}.")
    closing = " ".join(x for x in (city_line(p, park_city), "CV'm ekte." if p.has_cv else "") if x)
    contact = " · ".join(x for x in (p.phone, p.email) if x)
    links = " · ".join(f"{label}: {v}" for label, v in (("GitHub", p.github), ("Portfolyo", p.portfolio),
                                                       ("LinkedIn", p.linkedin)) if v)
    parts = [f"Merhaba {short} ekibi,", " ".join(intro)]
    if middle:
        parts.append(" ".join(middle))
    parts.append(closing)
    sign = "\n".join(x for x in ("Saygılarımla,", p.name, contact, links) if x)
    parts.append(sign)
    return subject, "\n\n".join(parts) + "\n"
