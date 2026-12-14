"""Kariyer.net ana sayfa oturum işaretleri: fikstürlerde seçici ve katlanmış metin eşleşmesi.

Oturumsuz fikstür 2026-12-14 curl çıktısından (yalnız başlık); oturumlu ve karışık sentetik (sitenin paketindeki
başlık şablonundan). Karar telefonda (mobile weblogin/nav markerVerdict); burada işaretlerin fikstürlere uyduğu sınanır.
"""
import re
from pathlib import Path

from app.live.sites import SITE_BY_NAME

FX = Path(__file__).parent / "fixtures" / "kariyernet"
MC = SITE_BY_NAME["kariyernet"]["marker_check"]
TR = str.maketrans("ıişğüöç", "iisguoc")


def fold(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace("İ", "i").replace("I", "ı").lower().translate(TR).replace("\u0307", "")).strip()


def has(html: str, m: dict) -> bool:
    if "selector" in m:
        for part in m["selector"].split(","):
            tag, attr, val = re.fullmatch(r'\s*([a-z]*)\[([a-z-]+)="([^"]+)"\]\s*', part).groups()
            if re.search(rf'<{tag or "[a-z]+"}\b[^>]*\s{attr}="{re.escape(val)}"', html):
                return True
        return False
    return m["text"] in fold(re.sub(r"<[^>]+>", " ", html))


def found(name: str) -> tuple[list, list]:
    html = (FX / name).read_text(encoding="utf-8")
    return [m["name"] for m in MC["logged_out"] if has(html, m)], [m["name"] for m in MC["logged_in"] if has(html, m)]


def test_logged_out_fixture():
    out, inn = found("kariyernet_logged_out.html")
    assert out == ["not_login_area", "login_link", "login_text"] and inn == []


def test_logged_in_fixture():
    out, inn = found("kariyernet_logged_in.html")
    assert inn == ["profile_area", "logout_button", "account_link"] and out == []


def test_mixed_fixture():
    out, inn = found("kariyernet_mixed.html")
    assert out and inn


def test_marker_shape():
    assert MC["url"] == "https://www.kariyer.net/"
    for m in MC["logged_out"] + MC["logged_in"]:
        assert re.fullmatch(r"[a-z0-9_]{1,40}", m["name"]) and (("selector" in m) ^ ("text" in m))
        if "text" in m:
            assert m["text"] == fold(m["text"])
