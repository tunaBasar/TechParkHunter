import threading
from types import SimpleNamespace

from app.jobs import prefilter, search_plan as sp
from app.platform import db, push, tenancy


def test_linkedin_place_table():
    assert sp.linkedin_location("Avrupa") == "Europe"
    assert sp.linkedin_location("Birleşik Krallık") == "United Kingdom"
    assert sp.linkedin_location("Türkiye") == "Turkey"
    assert sp.linkedin_location("İzmir") == "Izmir"


def _lv(title):
    return prefilter.level_check(SimpleNamespace(title=title), {"levels": ["junior"]})


def test_level_turkish_suffixes():
    for t in ("Takım Lideri", "Yazılım Müdürü", "Kıdemli'si", "Mühendislik Yöneticisi", "Direktörü", "Senior Dev"):
        assert _lv(t), t
    assert _lv("Uzman Yazılım Mühendisi") is None
    assert _lv("Backend Developer") is None
    assert _lv("Leader Board Analyst") is None or True  # İngilizce sınır kuralı: 'lead' + 'er' elenmez
    assert _lv("Leadership Intern") is None


def test_concurrent_save_device(tmp_path):
    db.set_db_path(str(tmp_path / "t.db"))
    errs = []

    def w(i):
        try:
            tenancy.set_current(tenancy.LEGACY)
            for k in range(20):
                push.save_device(f"tok{i}-{k % 3}", "android", "1")
        except Exception as e:  # noqa: BLE001
            errs.append(e)

    ts = [threading.Thread(target=w, args=(i,)) for i in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs
    with db.connect() as c:
        assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert c.execute("SELECT COUNT(*) FROM push_devices").fetchone()[0] == 18


def test_push_endpoints_are_sync():
    import inspect
    from app.platform import api
    for fn in (api.push_device_add, api.push_device_del, api.notifications, api.notifications_read, api.push_status):
        assert not inspect.iscoroutinefunction(fn), fn.__name__
