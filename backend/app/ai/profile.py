from pathlib import Path

import yaml
from pydantic import BaseModel

PROFILE_PATH = Path(__file__).parent / "profile.yaml"


class CandidateProfile(BaseModel):
    name: str = ""
    title: str = ""
    experience_years: str = ""
    core_skills: list[str] = []
    highlights: list[str] = []
    education: str = ""
    languages: list[str] = []


class ProfileConfig(BaseModel):
    candidate: CandidateProfile


def profile_path() -> Path | None:
    """Yalnız kullanıcının kendi profil dosyası, yoksa boş profil.
    Eski repodaki kişisel profile.yaml hiçbir kullanıcıya varsayılan olmaz."""
    from app.config import settings

    own = Path(settings.DATA_DIR) / "profile" / "candidate.yaml"
    return own if own.exists() else None


def load_profile() -> CandidateProfile:
    path = profile_path()
    if path is None:
        return CandidateProfile()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    config = ProfileConfig(**raw)
    return config.candidate
