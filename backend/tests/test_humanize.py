"""Humanize (onay kuyruğu): ayarlar, önizleme, Kabul et, Geri al, otomatik humanize.

Sağlayıcı ve web sitesi sahte; kişi sahte (Deniz Yılmaz, deniz@example.com). Hiçbir şey gönderilmez.
"""

from __future__ import annotations

import asyncio
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai import humanize
from app.ai.providers.base import ProviderError, ProviderNotConfigured
from app.outreach import routes, store
from app.platform.db import set_db_path

LIFE = ("# Deniz Yılmaz\n\nÖrnekşehir Üniversitesi Bilgisayar Mühendisliği, 2027. Python ve FastAPI ile REST "
        "servisleri geliştirdim. Kuzey Lojistik'te Go ile depo takip servisi yazıyorum. Gönüllü Kod Kulübü, 2021.")
SIGN = "\n\nDeniz Yılmaz\ndeniz@example.com\n+90 555 000 00 00"
BODY = ("Merhaba,\n\nŞirketinizin ürünlerini inceledim ve çok etkilendim. Ben Deniz, Python ve FastAPI ile REST "
        "servisleri geliştirdim. Kuzey Lojistik'te Go ile depo takip servisi yazıyorum. Ekibinize katkı sağlama "
        "fırsatı için heyecan duyuyorum. Uygun olursanız kısa bir görüşme yapabiliriz." + SIGN)
NATURAL = ("Merhaba,\n\nSitenizde AppSuite ürününüzü ve Ar-Ge ekibinizi gördüm. Kuzey Lojistik'te Go ile depo "
           "takip servisi yazıyorum, öncesinde Python ve FastAPI ile REST servisleri geliştirdim.\n\n"
           "Uygun görürseniz kısa bir görüşme yapabilir miyiz? CV'm ekte.")
SITE_HTML = ("<html><body><main><h1>Örnek Yazılım</h1><p>Belediyeler için AppSuite ve Wis Budget ürünleri. "
             "Ar-Ge merkezimiz İzmir'de.</p></main></body></html>")


@pytest.fixture
def env(tmp_path, monkeypatch):
    from app.campaign import parks, sites
    from app.knowledge import store as kstore

    set_db_path(str(tmp_path / "t.db"))
    store.init()
    kstore.init()
    kstore.add_document("hayat.md", LIFE.encode())
    with sqlite3.connect(tmp_path / "t.db") as c:
        from app.storage.db import CREATE_TABLE_SQL

        c.execute(CREATE_TABLE_SQL)
        c.execute("INSERT INTO companies (id, name, source, sector, description, website, contact_email) "
                  "VALUES ('c1','Örnek Yazılım A.Ş.','izmir_bilimpark','Yazılım','Kamu yazılımları',"
                  "'https://ornek.example.com','ik@ornek.example.com')")
    from app.campaign import websites

    monkeypatch.setattr(sites, "safe_url", lambda url: url)  # testte DNS yok
    monkeypatch.setattr(websites, "fetch", lambda url: SITE_HTML)  # ağa çıkılmaz
    calls: list[dict] = []
    reply = {"text": NATURAL}

    async def fake_run(task, system, prompt, **kw):
        calls.append({"task": task, "system": system, "prompt": prompt, **kw})
        if isinstance(reply.get("raise"), Exception):
            raise reply["raise"]
        return reply["text"]

    monkeypatch.setattr(humanize, "_run", fake_run)
    monkeypatch.setattr(humanize, "_signer", lambda: "Deniz Yılmaz")
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    cid = next(x["id"] for x in parks.user_companies() if x["name"].startswith("Örnek Yazılım"))
    iid = store.create_item({"type": "email", "company": "Örnek Yazılım A.Ş.", "company_key": "ornek",
                             "tk_company_id": cid, "campaign": "izmir_bilimpark", "draft_source": "mcp",
                             "to_addr": "ik@ornek.example.com", "subject": "Backend pozisyonu",
                             "attachment": "/tmp/cv.pdf", "body": BODY, "dedupe_key": "h1", "lang": "tr"})
    yield type("E", (), {"client": TestClient(app), "calls": calls, "reply": reply, "id": iid})
    set_db_path(None)


def preview(env) -> dict:
    r = env.client.post(f"/api/queue/{env.id}/humanize")
    assert r.status_code == 200, r.text
    return r.json()


# --- istenen davranışlar --------------------------------------------------------------------------

def test_signature_kept_exactly_and_never_sent_to_model(env):
    out = preview(env)
    assert out["body"].endswith(SIGN) and out["body"].count("deniz@example.com") == 1
    (call,) = env.calls
    assert "deniz@example.com" not in call["prompt"] and "+90 555" not in call["prompt"]
    assert call["task"] == "outreach" and call["examples"] is False  # mevcut sağlayıcı ve yönlendirme


def test_model_gets_subject_company_site_and_applicant(env, monkeypatch):
    monkeypatch.setattr("app.apply.applicant.get_applicant",
                        lambda: {"first_name": "Deniz", "last_name": "Yılmaz", "university": "Örnekşehir Üniversitesi",
                                 "email": "deniz@example.com", "phone": "+90 555 000 00 00", "city": "İzmir"})
    preview(env)
    p = env.calls[0]["prompt"]
    for part in ("Backend pozisyonu", "Örnek Yazılım", "Kamu yazılımları", "ornek.example.com", "AppSuite",
                 "Örnekşehir Üniversitesi", "İzmir"):
        assert part in p, part
    assert "deniz@example.com" not in p and "+90 555" not in p  # iletişim bilgisi modele gitmez


def test_subject_recipient_attachment_unchanged_after_accept(env):
    out = preview(env)
    r = env.client.post(f"/api/queue/{env.id}/humanize/accept", json={"body": out["body"], "original": out["original"]})
    assert r.status_code == 200, r.text
    item = store.get(env.id)
    assert item["subject"] == "Backend pozisyonu" and item["to_addr"] == "ik@ornek.example.com"
    assert item["attachment"] == "/tmp/cv.pdf" and item["status"] == "draft"
    assert item["body"] == out["body"] and item["can_revert"] and item["humanized_at"]
    assert r.json()["can_revert"] is True and "prev_body" not in r.json()


def test_no_bullets_or_parentheses_in_body(env):
    env.reply["text"] = ("Merhaba,\n\n**Neden size yazıyorum**\n- Sitenizde AppSuite ürününüzü gördüm\n"
                         "- Python ve FastAPI (Python web çatısı) ile REST servisleri geliştirdim\n"
                         "• Kuzey Lojistik'te Go ile depo takip servisi yazıyorum — bu iş bana çok uyuyor\n\n"
                         "Kısa bir görüşme yapabilir miyiz? CV'm ekte.")
    out = preview(env)
    body = out["body"][: -len(SIGN)]
    for bad in ("- ", "• ", "**", "(", ")", "—"):
        assert bad not in body, bad
    assert "Madde işaretleri düz yazıya çevrildi." in out["fixes"] and "Parantezler kaldırıldı." in out["fixes"]
    assert "AppSuite" in body and "Kuzey Lojistik" in body


def test_draft_unchanged_until_accept(env):
    out = preview(env)
    assert out["body"] != BODY
    assert store.get(env.id)["body"] == BODY and not store.get(env.id)["can_revert"]
    # Önizlemeden sonra taslak değiştiyse kabul reddedilir.
    store.update(env.id, {"body": BODY + "\nek"})
    r = env.client.post(f"/api/queue/{env.id}/humanize/accept", json={"body": out["body"], "original": BODY})
    assert r.status_code == 409 and store.get(env.id)["body"] == BODY + "\nek"


def test_revert_returns_previous_text(env):
    out = preview(env)
    env.client.post(f"/api/queue/{env.id}/humanize/accept", json={"body": out["body"], "original": out["original"]})
    r = env.client.post(f"/api/queue/{env.id}/revert")
    assert r.status_code == 200, r.text
    item = store.get(env.id)
    assert item["body"] == BODY and not item["can_revert"] and not item["humanized_at"]
    assert env.client.post(f"/api/queue/{env.id}/revert").status_code == 409  # ikinci kez yok


def test_company_product_sentence_not_dropped(env):
    out = preview(env)
    assert "Sitenizde AppSuite ürününüzü ve Ar-Ge ekibinizi gördüm." in out["body"]
    assert not any("AppSuite" in d["metin"] or "Ar-Ge" in d["metin"] for d in out["dropped"])
    env.client.post(f"/api/queue/{env.id}/humanize/accept", json={"body": out["body"], "original": out["original"]})
    item = store.get(env.id)
    assert not any("AppSuite" in w or "Ar-Ge" in w for w in item["warnings"]), (item["warnings"], item["review"])


def test_invented_candidate_claim_still_dropped(env):
    env.reply["text"] = NATURAL + " Daha önce Google'da 3 yıl çalıştım."
    out = preview(env)
    assert "Google" not in out["body"] and any("Google" in d["metin"] for d in out["dropped"])


def test_empty_prompt_uses_default(env):
    r = env.client.put("/api/humanize/settings", json={"prompt": "Kısa yaz. Yalnız gövdeyi döndür."})
    assert r.json()["custom"] is True and r.json()["prompt"] == "Kısa yaz. Yalnız gövdeyi döndür."
    preview(env)
    assert env.calls[-1]["system"] == "Kısa yaz. Yalnız gövdeyi döndür."
    r = env.client.put("/api/humanize/settings", json={"prompt": "   "})
    out = r.json()
    assert out["custom"] is False and out["prompt"] == humanize.DEFAULT_PROMPT == out["default_prompt"]
    preview(env)
    assert env.calls[-1]["system"] == humanize.DEFAULT_PROMPT


# --- ayarlar ve hatalar ------------------------------------------------------------------------------

def test_settings_defaults_and_limits(env):
    s = env.client.get("/api/humanize/settings").json()
    assert s == {"prompt": humanize.DEFAULT_PROMPT, "default_prompt": humanize.DEFAULT_PROMPT,
                 "custom": False, "auto": False}
    assert env.client.put("/api/humanize/settings", json={"prompt": "x" * 9000}).status_code == 400
    assert env.client.put("/api/humanize/settings", json={"auto": True}).json()["auto"] is True


def test_default_prompt_has_no_real_person():
    p = humanize.DEFAULT_PROMPT
    assert "BAŞVURAN" in p and "Yalnızca yeni mail gövdesini döndür" in p
    assert "Örnekşehir" in p  # örnek sahte kişiye ait


@pytest.mark.parametrize("reply,code,text", [
    ({"raise": ProviderNotConfigured("'outreach' görevi için sağlayıcı atanmamış. Ayarlar > Sağlayıcılar.")},
     409, "Sağlayıcılar"),
    ({"raise": ProviderError("zaman aşımı")}, 502, "hata verdi"),
    ({"text": "Merhaba."}, 409, "uzunluğu"),
    ({"text": "   "}, 409, "boş"),
])
def test_errors_leave_draft_unchanged(env, reply, code, text):
    env.reply.clear()
    env.reply.update(reply)
    r = env.client.post(f"/api/queue/{env.id}/humanize")
    assert r.status_code == code and text in r.json()["detail"], r.text
    assert store.get(env.id)["body"] == BODY


def test_only_editable_email_drafts(env):
    assert env.client.post("/api/queue/999/humanize").status_code == 404
    inv = store.create_item({"type": "linkedin_invite", "company": "F", "profile_url": "https://www.linkedin.com/in/x/",
                             "body": "Merhaba, bağlantı kurmak isterim.", "dedupe_key": "h2"})
    assert env.client.post(f"/api/queue/{inv}/humanize").status_code == 409
    assert store.transition(env.id, "draft", "approved")
    assert env.client.post(f"/api/queue/{env.id}/humanize").status_code == 409
    assert env.calls == []


def test_patch_rechecks_and_clears_old_warning(env):
    store.update(env.id, {"warnings": ["İnceleme sorun buldu: eski (Ad Hayat Belgesinde yok: AppSuite)"],
                          "review": {"ok": False, "issues": ["eski"]}})
    clean = NATURAL + SIGN
    assert env.client.patch(f"/api/queue/{env.id}", json={"body": clean}).status_code == 200
    item = store.get(env.id)
    assert not any("İnceleme" in w for w in item["warnings"]) and item["review"]["rechecked"] is True


# --- otomatik humanize -----------------------------------------------------------------------------

def test_auto_humanize_only_new_drafts_when_enabled(env):
    asyncio.run(humanize.auto_job())
    assert env.calls == []  # varsayılan kapalı
    humanize.save_settings(auto=True)
    asyncio.run(humanize.auto_job())
    assert env.calls == [] and store.get(env.id)["body"] == BODY  # açılmadan önceki taslak dokunulmaz
    new = store.create_item({"type": "email", "company": "Örnek Yazılım A.Ş.", "company_key": "ornek2",
                             "tk_company_id": store.get(env.id)["tk_company_id"], "campaign": "izmir_bilimpark",
                             "draft_source": "mcp", "to_addr": "ik2@ornek.example.com", "subject": "Backend",
                             "body": BODY, "dedupe_key": "h3", "lang": "tr"})
    assert asyncio.run(humanize.auto_job())["done"] == 1
    item = store.get(new)
    assert item["body"].endswith(SIGN) and item["body"] != BODY and item["can_revert"]
    assert item["status"] == "draft"  # gönderilmez
    assert asyncio.run(humanize.auto_job())["done"] == 0  # ikinci kez dokunmaz


def test_claude_bridge_allows_humanize_but_not_send():
    from app.mcp import app_api

    for path in ("/api/queue/5/humanize", "/api/queue/5/humanize/accept", "/api/queue/5/revert",
                 "/api/humanize/settings"):
        assert app_api.blocked("POST", path) is None, path
    assert app_api.blocked("POST", "/api/queue/approve")
