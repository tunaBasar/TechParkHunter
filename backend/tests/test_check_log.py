"""Telefon oturum kontrolü günlüğü: POST/GET /api/live/check-log. Kişi sahtedir."""
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401

BASE = {"site": "toptalent", "result": "logged_in", "reason": "Oturum açık",
        "final_host": "toptalent.co", "final_path": "/basvurularim",
        "flags": {"password": False, "email": True, "challenge": False, "settled": True, "cookie": None}}


def test_check_log_store_and_isolation(app_client):
    a, b = _two_users(app_client)
    r = app_client.post("/api/live/check-log", json=BASE, headers=_h(a["token"]))
    assert r.status_code == 200, r.text
    got = app_client.get("/api/live/check-log", headers=_h(a["token"])).json()
    assert len(got) == 1 and got[0]["site"] == "toptalent" and got[0]["flags"]["email"] is True and got[0]["at"]
    assert app_client.get("/api/live/check-log", headers=_h(b["token"])).json() == []


def test_check_log_strips_query_and_keeps_50(app_client):
    a, _ = _two_users(app_client)
    leak = dict(BASE, final_path="/tr/profil?token=GIZLI123#x", final_host="https://toptalent.co/a?b=c",
                flags=dict(BASE["flags"], value="li_at=GIZLI123"))
    assert app_client.post("/api/live/check-log", json=leak, headers=_h(a["token"])).status_code == 200
    row = app_client.get("/api/live/check-log", headers=_h(a["token"])).json()[0]
    assert "GIZLI123" not in str(row)
    assert row["final_path"] == "/tr/profil" and row["final_host"] == "toptalent.co"
    for i in range(55):
        app_client.post("/api/live/check-log", json=dict(BASE, reason=f"r{i}"), headers=_h(a["token"]))
    rows = app_client.get("/api/live/check-log", headers=_h(a["token"])).json()
    assert len(rows) == 50 and rows[0]["reason"] == "r54"


def test_check_log_validation(app_client):
    a, _ = _two_users(app_client)
    assert app_client.post("/api/live/check-log", json=dict(BASE, site="yok"), headers=_h(a["token"])).status_code == 400
    assert app_client.post("/api/live/check-log", json=dict(BASE, result="x"), headers=_h(a["token"])).status_code == 422
    assert app_client.post("/api/live/check-log", json=BASE).status_code == 401


def test_check_log_markers_names_only(app_client):
    a, _ = _two_users(app_client)
    body = dict(BASE, site="kariyernet", markers=["in:profile_area", "out:login_link", "Merhaba Deniz", "in:<b>"])
    assert app_client.post("/api/live/check-log", json=body, headers=_h(a["token"])).status_code == 200
    row = app_client.get("/api/live/check-log", headers=_h(a["token"])).json()[0]
    assert row["markers"] == ["in:profile_area", "out:login_link"]
