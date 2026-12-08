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
    """Depodaki profile.yaml taşınan ilk hesabındır (kişiye özel). Diğer kullanıcılar
    kendi `<DATA_DIR>/profile/candidate.yaml` dosyasını kullanır; yoksa boş profil."""
    from app.config import settings
    from app.platform.tenancy import current_user_id

    own = Path(settings.DATA_DIR) / "profile" / "candidate.yaml"
    if own.exists():
        return own
    return PROFILE_PATH if current_user_id() == 1 else None


def load_profile() -> CandidateProfile:
    path = profile_path()
    if path is None:
        return CandidateProfile()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    config = ProfileConfig(**raw)
    return config.candidate
