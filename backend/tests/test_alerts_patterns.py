"""Alarm e-postası kalıpları: izleme bağlantılarını çözme, tür ayrımı. Tüm veriler sahtedir."""

from __future__ import annotations

import base64
import email.message
import gzip
import json
from urllib.parse import quote

from app.alerts import parser, reader


def _cts(url: str, cut: int = 0) -> str:
    raw = gzip.compress(json.dumps({"u": url, "m": {"tk": "faketk"}}).encode())
    tok = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return "https://cts.indeed.com/v3/" + (tok[:-cut] if cut else tok) + "/PD"


def _mandrill(url: str) -> str:
    inner = json.dumps({"u": 1, "url": url})
    p = base64.urlsafe_b64encode(json.dumps({"s": "sig", "v": 2, "p": inner}).encode()).decode().rstrip("=")
    return f"https://mandrillapp.com/track/click/1/example.test?p={p}"


def _mail(sender: str, subject: str, hrefs: list[str]) -> email.message.EmailMessage:
    m = email.message.EmailMessage()
    m["From"], m["Subject"] = sender, subject
    m.set_content("x")
    m.add_alternative("".join(f'<a href="{h}">Örnek İlan Başlığı</a>' for h in hrefs) or "<p>x</p>",
                      subtype="html")
    return m


def test_indeed_alert_decodes_tracking_and_skips_noise():
    mail = _mail('"Indeed" <donotreply@match.indeed.com>', "Örnek AŞ şirketinde Yazılımcı", [
        _cts("https://tr.indeed.com/rc/clk?jk=0123456789abcdef&from=x"),
        _cts("https://match.indeed.com/invitations/pause?tk=1"),
        _cts("https://subscriptions.indeed.com/optout?tk=1"),
        _cts("https://tr.indeed.com/legal?hl=tr"),
        "https://go.onelink.me/123?af_xp=custom",
    ])
    res = parser.analyze(mail)
    assert res.kind == "alert"
    assert [(l.external_id, l.url) for l in res.links] == [
        ("0123456789abcdef", "https://tr.indeed.com/viewjob?jk=0123456789abcdef")]


def test_indeed_truncated_tracking_link_still_decodes_prefix():
    link = _cts("https://tr.indeed.com/rc/clk?jk=fedcba9876543210&from=ja_mail_long_parameter", cut=25)
    assert parser.canonical("indeed", link) == (
        "fedcba9876543210", "https://tr.indeed.com/viewjob?jk=fedcba9876543210")


def test_indeed_direct_dl_link():
    assert parser.canonical("indeed", "https://tr.indeed.com/rc/clk/dl?jk=00aa11bb22cc33dd&from=ja")[0] \
        == "00aa11bb22cc33dd"


def test_indeed_apply_confirmation_is_not_a_job():
    mail = _mail("Indeed Başvuru <indeedapply@indeed.com>", "Indeed Başvuru: Örnek Mühendis", [
        "https://apply.indeed.com/indeedapply/confirmemail/viewjob?iaUid=1&next=https%3A%2F%2Fats.example.test%2Fj%2F1",
        "https://tr.indeed.com/cmp/Ornek-Sirket", "https://www.indeed.com/legal"])
    res = parser.analyze(mail)
    assert res.kind == "apply_confirmation" and res.links == []
    assert parser.extract_job_links(mail) == []


def test_kariyernet_schemeless_job_link_and_opaque_redirects():
    mail = _mail('"Kariyer.net" <aday@e.kariyer.net>', "Sana uygun yeni ilanlar derledik!", [
        "www.kariyer.net/is-ilani/ornek-sirket-yazilim-gelistirici-1234567",
        "https://link.kariyer.net/p/be/cl/00000000-0000-0000-0000-000000000000/opaqueOpaque",
        "https://www.kariyer.net/genel-kosullar"])
    res = parser.analyze(mail)
    assert res.kind == "alert"
    assert [l.external_id for l in res.links] == ["1234567"]
    assert res.links[0].url.startswith("https://www.kariyer.net/is-ilani/")


def test_kariyernet_readable_tracking_link_unwraps():
    target = "https://www.kariyer.net/is-ilani/ornek-yazilim-7654321"
    link = "https://link.kariyer.net/p/te/cl/" + quote(target, safe="").replace("%2F", "_s_l_") + "/sig"
    assert parser.canonical("kariyernet", link)[0] == "7654321"
    # ayarlar sayfası ilan değil
    assert parser.canonical("kariyernet", "https://link.kariyer.net/p/te/cl/https%3a_s_l__s_l_kariyer.net_s_l_ayarlar/s") is None


def test_kariyernet_newsletter_is_marketing_and_ilan_subject_is_unrecognized():
    news = _mail('"Kariyer.net" <aday@e.kariyer.net>', "Mülakatta fark yarat!", [
        "https://link.kariyer.net/p/be/cl/1/aaaa", "https://www.kariyer.net/iletisim"])
    assert parser.analyze(news).kind == "marketing"
    weekly = _mail('"Kariyer.net" <aday@e.kariyer.net>', "Bu hafta yayınlanan ilanlar", [
        "https://link.kariyer.net/p/be/cl/1/aaaa"])
    assert parser.analyze(weekly).kind == "unrecognized"
    login = _mail('"Kariyer.net" <aday@e.kariyer.net>', "Hesabına yeni bir cihazdan giriş yapıldı", [])
    assert parser.analyze(login).kind == "marketing"


def test_youthall_sender_known_and_tracking_unwrap():
    mail = _mail('"Youthall" <no-reply@youthall.com>', "Doğum günün kutlu olsun", [
        _mandrill("https://www.facebook.com/example"), "https://apps.apple.com/tr/app/x/id1"])
    assert parser.sender_site(mail) == "youthall"
    assert parser.analyze(mail).kind == "marketing"
    job = _mandrill("https://www.youthall.com/tr/ornek-sirket/yazilim-stajyeri_4242/")
    assert parser.canonical("youthall", job)[0] == "ornek-sirket/yazilim-stajyeri_4242"


def test_other_senders_ignored():
    mail = _mail("x <posta@email.example.test>", "Yeni ilanlar", ["https://example.test/is-ilani/1-123456"])
    assert parser.analyze(mail).kind == "other_sender"


def test_reader_sends_only_unrecognized_to_unparsed():
    msgs = {
        b"1": _mail('"Kariyer.net" <aday@e.kariyer.net>', "Mülakatta fark yarat!", ["https://link.kariyer.net/p/be/cl/1/a"]),
        b"2": _mail('"Kariyer.net" <aday@e.kariyer.net>', "Bu hafta yayınlanan ilanlar", ["https://link.kariyer.net/p/be/cl/1/a"]),
        b"3": _mail("Indeed Başvuru <indeedapply@indeed.com>", "Indeed Başvuru: Örnek", ["https://www.indeed.com"]),
        b"4": _mail('"Indeed" <donotreply@match.indeed.com>', "Örnek AŞ şirketinde X",
                    [_cts("https://tr.indeed.com/rc/clk?jk=0123456789abcdef")]),
    }

    class IMAP:
        def __init__(self, host): pass
        def login(self, *a): pass
        def select(self, *a, **k): pass
        def search(self, *a): return "OK", [b" ".join(msgs)] if a[1] == "FROM" and a[2] == "kariyer.net" else [b""]
        def fetch(self, mid, spec): return "OK", [(b"h", msgs[mid].as_bytes())]
        def logout(self): pass

    unparsed, conf, stats = [], [], {}
    links = reader.read_alert_links("a@x.test", "pw", imap_factory=IMAP, unparsed=unparsed,
                                    confirmations=conf, stats=stats)
    assert [l.external_id for l in links] == ["0123456789abcdef"]
    assert len(unparsed) == 1 and "ilanlar" in str(unparsed[0]["Subject"])
    assert len(conf) == 1
    assert stats == {"marketing": 1, "unrecognized": 1, "apply_confirmation": 1, "alert": 1}
