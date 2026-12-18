"""Onaylı kuyruk öğelerini sırayla, aralıklı ve günlük limitlerle gönderir.

Güvenlik değişmezleri (testli):
- Yalnızca status='approved' öğe gönderilir; `_claim` tek kapıdır (atomik geçiş).
- LinkedIn'de "Gönder" tıklaması yalnızca `send_invite_item` içinde, `driver.submit` ile yapılır.
- Günlük limitler (daily_email_limit, daily_invite_limit) gönderme fonksiyonlarının içinde zorunlu.
- LinkedIn limit/uyarı/captcha görülürse hemen durulur, kalanlar beklemeye alınır.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from app.outreach import store

log = logging.getLogger(__name__)

DAILY_KEY = {"email": "daily_email_limit", "linkedin_invite": "daily_invite_limit"}
GAP_SECONDS = (120.0, 300.0)  # LinkedIn davetleri arası
EMAIL_GAP_SECONDS = (60.0, 120.0)  # mailler arası (scripts/send_batch ile aynı)
# Gmail'e ulaşılamazsa art arda denemeler arası bekleme (sn); son değer tekrarlanır.
RETRY_DELAYS = (60, 120, 300, 600)


def default_gap(type: str, rand=random.uniform) -> float:
    lo, hi = EMAIL_GAP_SECONDS if type == "email" else GAP_SECONDS
    return rand(lo, hi)

RESTRICTION_MARKERS = {
    "weekly_limit": ("weekly invitation limit", "weekly limit", "haftalık davet", "haftalık sınır",
                     "invitation limit", "davet sınırı"),
    "captcha": ("captcha", "security verification", "güvenlik doğrulaması", "i'm not a robot",
                "robot değilim", "let's do a quick security check"),
    "restricted": ("temporarily restricted", "unusual activity", "olağan dışı", "geçici olarak kısıtlandı",
                   "account has been restricted", "hesabınız kısıtlandı"),
}
HALT_DAYS = {"weekly_limit": 7, "captcha": 1, "restricted": 1, "login": 1}
HALT_TEXT = {"weekly_limit": "LinkedIn haftalık davet limitine ulaşıldı.",
             "captcha": "LinkedIn güvenlik doğrulaması (captcha) istedi.",
             "restricted": "LinkedIn hesapta olağan dışı etkinlik uyarısı verdi.",
             "login": "LinkedIn oturumu kapalı; giriş gerekiyor."}


class NotApproved(RuntimeError):
    """Öğe onaylı değil: gönderilemez."""


class LimitReached(RuntimeError):
    pass


class SmtpUnavailable(RuntimeError):
    """Gmail'e bağlanılamadı; öğe onaylı kaldı, sonraki turda yeniden denenir."""


class HeldForReview(RuntimeError):
    """Alıcı doğrulanmamış bir siteden: gönderilmedi, taslağa döndü, kullanıcıya soruluyor."""


class LinkedInHalt(RuntimeError):
    def __init__(self, reason: str):
        super().__init__(HALT_TEXT.get(reason, reason))
        self.reason = reason


def detect_restriction(text: str) -> str | None:
    t = (text or "").lower()
    for reason, markers in RESTRICTION_MARKERS.items():
        if any(m in t for m in markers):
            return reason
    return None


# ---- limitler ----

def daily_limit(type: str) -> int:
    from app.platform.settings import get_setting
    return max(0, int(get_setting(DAILY_KEY[type], 10)))


def remaining_today(type: str) -> int:
    return max(0, daily_limit(type) - store.count_sent_today(type))


def linkedin_pause() -> dict | None:
    p = store.get_state("linkedin_pause")
    if p and p.get("until") and p["until"] > datetime.now().astimezone().isoformat(timespec="seconds"):
        return p
    return None


def pause_linkedin(reason: str) -> dict:
    until = (datetime.now().astimezone() + timedelta(days=HALT_DAYS.get(reason, 1))).isoformat(timespec="seconds")
    p = {"reason": reason, "message": HALT_TEXT.get(reason, reason), "until": until, "at": store.now_iso()}
    store.set_state("linkedin_pause", p)
    try:
        from app.platform.notifications import send_push
        send_push("LinkedIn gönderimi durdu", p["message"] + " Bekleyen davetler beklemede.", "/kuyruk")
    except Exception:
        log.exception("Push gönderilemedi")
    return p


def clear_linkedin_pause() -> None:
    store.set_state("linkedin_pause", None)


# ---- Gmail'e ulaşılamadığında yeniden deneme ----

def _iso_in(seconds: float) -> str:
    return (datetime.now().astimezone() + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def email_retry() -> dict | None:
    """Son bağlantı hatası ve otomatik yeniden deneme zamanı; sorun yoksa None."""
    return store.get_state("email_retry") or None


def note_smtp_failure(error: str) -> dict:
    prev = email_retry() or {}
    attempts = int(prev.get("attempts") or 0) + 1
    delay = RETRY_DELAYS[min(attempts, len(RETRY_DELAYS)) - 1]
    now = store.now_iso()
    r = {"error": error, "since": prev.get("since") or now, "last_attempt_at": now,
         "next_attempt_at": _iso_in(delay), "attempts": attempts}
    store.set_state("email_retry", r)
    return r


def clear_smtp_failure() -> None:
    if store.get_state("email_retry"):
        store.set_state("email_retry", None)


def retry_due() -> bool:
    """Zamanlanmış tur gönderebilir mi: hata yoksa ya da bekleme süresi dolduysa."""
    r = email_retry()
    return not r or (r.get("next_attempt_at") or "") <= store.now_iso()


def retry_now() -> None:
    """Kullanıcı 'Şimdi tekrar dene' dedi: beklemeyi kaldırıp turu başlatır (yalnız onaylı öğeler)."""
    r = email_retry()
    if r:
        store.set_state("email_retry", {**r, "next_attempt_at": store.now_iso()})
    kick()


# ---- tek kapı ----

def hold_unverified(item: dict) -> None:
    """Alıcı doğrulanmamış bir siteden geldiyse göndermez: taslağa döndürür, kullanıcıya sorar."""
    if item.get("type") != "email" or not item.get("tk_company_id"):
        return
    from app.campaign import companies

    comp = companies.status_map([item["tk_company_id"]]).get(str(item["tk_company_id"]))
    if not companies.recipient_unverified(item, comp):
        return
    site = comp.get("website") or ""
    warn = companies.UNVERIFIED_WARNING.format(site=site)
    warnings = [w for w in (item.get("warnings") or []) if not w.startswith("doğrulanmamış site")] + [warn]
    store.transition(item["id"], "approved", "draft",
                     extra={"approved_at": "", "error": companies.UNVERIFIED_HOLD.format(site=site),
                            "warnings": json.dumps(warnings, ensure_ascii=False)})
    try:
        from app.platform.notifications import send_push
        send_push("Mail bekletildi", f"{item.get('company') or 'Bir firma'}: alıcı doğrulanmamış bir siteden. "
                  "Kampanya'da siteyi onayla ya da adresi düzelt.", "/kuyruk")
    except Exception:
        log.exception("Bildirim gönderilemedi")
    raise HeldForReview(f"Öğe {item['id']}: alıcı doğrulanmamış siteden; taslağa döndü.")


def _claim(item_id: int, type: str) -> dict:
    """Öğeyi 'approved' -> 'sending' yapar; onaylı değilse NotApproved."""
    if not store.transition(item_id, "approved", "sending", type=type):
        raise NotApproved(f"Öğe {item_id} onaylı değil ya da türü '{type}' değil; gönderilmez.")
    return store.get(item_id)


def _release(item_id: int, to: str = "approved", **extra) -> None:
    store.transition(item_id, "sending", to, extra=extra)


def _finish(item: dict) -> None:
    from app.platform import applications
    kind = "Mail" if item["type"] == "email" else "LinkedIn daveti"
    applications.insert_records([{
        "company": item["company"], "position": item["job_title"], "channel": item["type"],
        "applied_at": store.today(), "status": f"{kind} gönderildi",
        "notes": item["to"] if item["type"] == "email" else item["profile_url"],
        "source_ref": f"outreach:{item['id']}", "cv_path": item.get("attachment") or "",
    }])


# ---- mail ----

def _email_service():
    from app.api.deps import get_email_service
    return get_email_service()


def _outbox_dir() -> Path:
    from app.config import settings
    return Path(settings.DATA_DIR) / "outbox"


async def send_email_item(item_id: int, *, email_service=None, outbox_dir: Path | None = None) -> dict:
    from app.email.history import blocked_reason, record_sent
    from app.email.service import EmailNotSentError, EmailServiceError

    item = store.get(item_id)
    if item is None or item["type"] != "email" or item["status"] != "approved":
        raise NotApproved(f"Öğe {item_id} onaylı bir mail değil; gönderilmez.")
    hold_unverified(item)
    if remaining_today("email") <= 0:
        raise LimitReached("Günlük mail limiti doldu; kalanlar yarına kalır.")
    item = _claim(item_id, "email")
    outbox = outbox_dir or _outbox_dir()
    try:
        why = blocked_reason(outbox, item["tk_company_id"] or f"outreach:{item['company_key']}", item["to_addr"])
        if why:
            _release(item_id, "failed", error=why)
            return store.get(item_id)
        svc = email_service or _email_service()
        if not svc.is_configured:
            _release(item_id, "failed", error="Gmail gönderimi yapılandırılmamış (adres ve uygulama şifresi).")
            return store.get(item_id)
        attachments = []
        if item["attachment"]:
            p = Path(item["attachment"])
            if not p.exists():
                _release(item_id, "failed", error=f"CV dosyası bulunamadı: {p.name}")
                return store.get(item_id)
            from app.config import settings
            attachments = [(p.read_bytes(), settings.CV_ATTACHMENT_NAME)]
        await svc.send_email(item["to_addr"], item["subject"], item["body"], attachments=attachments)
    except EmailNotSentError as exc:
        # Mail iletilmedi: hatalıya düşürmeden onaylı bırak, bu turu durdur.
        _release(item_id, "approved", error=str(exc))
        raise SmtpUnavailable(str(exc)) from exc
    except EmailServiceError as exc:
        _release(item_id, "failed", error=str(exc))
        return store.get(item_id)
    except Exception as exc:
        _release(item_id, "failed", error=f"Beklenmeyen hata: {exc}")
        return store.get(item_id)
    store.transition(item_id, "sending", "sent", extra={"sent_at": store.now_iso(), "sent_day": store.today(), "error": ""})
    item = store.get(item_id)
    record_sent(outbox, {"id": item["tk_company_id"] or f"outreach:{item['company_key']}", "source": "outreach",
                         "name": item["company"], "to": item["to_addr"], "subject": item["subject"],
                         "body": item["body"], "sent_at": item["sent_at"], "via": "outreach"})
    _finish(item)
    await _mark_teknokent_applied(item)
    return item


async def _mark_teknokent_applied(item: dict) -> None:
    if not item.get("tk_company_id"):
        return
    try:
        from app.api.deps import get_db
        await get_db().update_fields(item["tk_company_id"], {"application_status": "applied"})
    except Exception:
        log.exception("Teknokent durumu güncellenemedi")


# ---- LinkedIn daveti ----

class PlaywrightDriver:
    """LinkedIn profil sayfasını sürer. Gönder tıklaması yalnızca `submit` içindedir."""

    def __init__(self, page, br):
        self.page, self.br = page, br

    async def open(self, url: str) -> str:
        await self.page.goto(url, wait_until="domcontentloaded")
        await self.br.human_pause()
        return "login_wall" if await self.br.is_login_wall(self.page) else "ok"

    async def page_text(self) -> str:
        try:
            return await self.page.inner_text("body", timeout=3000)
        except Exception:
            return ""

    def _btn(self, pattern: str):
        return self.page.get_by_role("button", name=re.compile(pattern, re.I)).first

    async def profile_state(self) -> str:
        text = (await self.page_text()).lower()
        if await self._btn(r"^(connect|bağlan|bağlantı kur)").count():
            return "can_connect"
        if await self._btn(r"^(pending|beklemede)").count():
            return "pending"
        if "1st" in text or "1." in text and "derece" in text:
            return "connected"
        return "unknown"

    async def start_connect(self) -> None:
        await self.br.human_pause()
        await self._btn(r"^(connect|bağlan|bağlantı kur)").click()
        await self.br.human_pause()

    async def note_allowed(self) -> bool:
        btn = self._btn(r"(add a note|not ekle)")
        if not await btn.count() or not await btn.is_enabled():
            return False
        t = (await self.page_text()).lower()
        return not any(m in t for m in ("premium", "personalized invitations", "kişiselleştirilmiş"))

    async def fill_note(self, note: str) -> None:
        await self._btn(r"(add a note|not ekle)").click()
        await self.br.human_pause(0.8, 1.6)
        box = self.page.locator("textarea").first
        await box.click()
        await self.page.keyboard.type(note, delay=60)
        await self.br.human_pause()

    async def submit(self, with_note: bool) -> None:
        pat = r"^(send|gönder)( invitation| now| davet)?$" if with_note else r"^(send without a note|notsuz gönder|send|gönder)"
        await self._btn(pat).click()
        await self.br.human_pause(2, 4)


@asynccontextmanager
async def _default_driver():
    from app.automation import browser as br
    async with br.browser_session() as ctx:
        page = await ctx.new_page()
        try:
            yield PlaywrightDriver(page, br)
        finally:
            await page.close()


async def send_invite_item(item_id: int, *, driver_factory=None) -> dict:
    """Onaylı bir LinkedIn davetini gönderir. Onaysız öğede NotApproved; tarayıcı açılmaz."""
    item = store.get(item_id)
    if item is None or item["type"] != "linkedin_invite" or item["status"] != "approved":
        raise NotApproved(f"Öğe {item_id} onaylı bir LinkedIn daveti değil; gönderilmez.")
    from app.live.sites import INVITES_OFF, linkedin_server_enabled

    if not linkedin_server_enabled():
        # Önceden onaylanmış davet: tarayıcı açılmaz, öğe düzgün hata ile düşer.
        store.transition(item_id, "approved", "failed", extra={"error": INVITES_OFF})
        return store.get(item_id)
    if pause := linkedin_pause():
        raise LinkedInHalt(pause["reason"])
    if remaining_today("linkedin_invite") <= 0:
        raise LimitReached("Günlük davet limiti doldu; kalanlar yarına kalır.")
    item = _claim(item_id, "linkedin_invite")
    note = (item["body"] or "").strip()
    use_note = bool(note) and not item["without_note"]
    try:
        async with (driver_factory or _default_driver)() as d:
            if await d.open(item["profile_url"]) == "login_wall":
                raise LinkedInHalt("login")
            if reason := detect_restriction(await d.page_text()):
                raise LinkedInHalt(reason)
            state = await d.profile_state()
            if state in ("pending", "connected"):
                _release(item_id, "failed", error="Bu kişiyle zaten bağlantı ya da bekleyen davet var.")
                return store.get(item_id)
            if state != "can_connect":
                _release(item_id, "failed", error="Profilde 'Bağlan' düğmesi bulunamadı.")
                return store.get(item_id)
            await d.start_connect()
            if reason := detect_restriction(await d.page_text()):
                raise LinkedInHalt(reason)
            if use_note:
                if await d.note_allowed():
                    await d.fill_note(note)
                else:
                    store.set_state("linkedin_note_quota", {"exhausted_at": store.now_iso()})
                    warn = list(item["warnings"]) + ["LinkedIn not hakkı bitti (ücretsiz hesap)."]
                    if not item["without_note"]:
                        store.transition(item_id, "sending", "draft",
                                         extra={"warnings": json.dumps(warn, ensure_ascii=False),
                                                "error": "Not hakkı bitti. 'Notsuz gönder'i seçip yeniden onaylayın."})
                        return store.get(item_id)
                    use_note = False
            await d.submit(with_note=use_note)
            if reason := detect_restriction(await d.page_text()):
                raise LinkedInHalt(reason)
    except LinkedInHalt as halt:
        _release(item_id, "approved", error=str(halt))
        pause_linkedin(halt.reason)
        raise
    except Exception as exc:
        if type(exc).__name__ == "BrowserBusy":
            _release(item_id, "approved", error="Tarayıcı meşgul; sonra denenecek.")
            raise
        _release(item_id, "failed", error=f"Davet gönderilemedi: {exc}")
        return store.get(item_id)
    store.transition(item_id, "sending", "sent", extra={"sent_at": store.now_iso(), "sent_day": store.today(), "error": ""})
    item = store.get(item_id)
    _finish(item)
    return item


# ---- sıra ----

# Kullanıcı başına kilit ve arka plan görevi (bir kullanıcının kuyruğu diğerini bekletmez).
_locks: dict = {}
_tasks: dict = {}
_next_send: dict = {}  # kullanıcı -> mailler arası beklemenin bitişi (ISO)


def _uid():
    from app.platform.tenancy import current_user_id

    return current_user_id()


def _get_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    cur = _locks.get(_uid())
    if cur is None or cur[1] is not loop:
        cur = (asyncio.Lock(), loop)
        _locks[_uid()] = cur
    return cur[0]


def next_item() -> dict | None:
    """Sıradaki gönderilebilir onaylı öğe (limiti dolan tür ve duraklatılmış LinkedIn atlanır)."""
    for it in store.list_items(statuses=("approved",)):
        if it["type"] not in DAILY_KEY:
            continue
        if remaining_today(it["type"]) <= 0:
            continue
        if it["type"] == "linkedin_invite" and linkedin_pause():
            continue
        return it
    return None


async def run_queue(*, sleep=asyncio.sleep, gap=None, email_service=None, driver_factory=None,
                    outbox_dir: Path | None = None) -> dict:
    """Onaylı öğeleri sırayla gönderir. Aynı anda tek çalışır."""
    lock = _get_lock()
    if lock.locked():
        return {"sent": 0, "running": True}
    sent = 0
    uid = _uid()
    async with lock:
        first = True
        while (it := next_item()) is not None:
            if not first:
                wait = gap() if gap else default_gap(it["type"])
                _next_send[uid] = _iso_in(wait if isinstance(wait, (int, float)) else 0)
                try:
                    await sleep(wait)
                finally:
                    _next_send.pop(uid, None)
                if (it := next_item()) is None:
                    break
            first = False
            try:
                if it["type"] == "email":
                    res = await send_email_item(it["id"], email_service=email_service, outbox_dir=outbox_dir)
                    clear_smtp_failure()  # Gmail'e ulaşıldı (gönderildi ya da reddedildi)
                else:
                    res = await send_invite_item(it["id"], driver_factory=driver_factory)
                sent += res["status"] == "sent"
            except (LimitReached, NotApproved):
                continue
            except HeldForReview:
                first = True  # gönderilmedi: sıradakine beklemeden geçilir
                continue
            except SmtpUnavailable as exc:
                note_smtp_failure(str(exc))
                break  # bağlantı yok: kalanlar onaylı bekler, RETRY_DELAYS sonra yeniden denenir
            except LinkedInHalt:
                continue
            except Exception as exc:
                if type(exc).__name__ == "BrowserBusy":
                    break  # sonraki zamanlanmış çalıştırmada tekrar denenir
                log.exception("Gönderim hatası")
                break
    return {"sent": sent, "running": False}


def kick() -> None:
    """Arka plan gönderimini başlatır (onaydan sonra)."""
    t = _tasks.get(_uid())
    if t is None or t.done():
        _tasks[_uid()] = asyncio.create_task(run_queue())


def _running() -> bool:
    t = _tasks.get(_uid())
    lk = _locks.get(_uid())
    return (t is not None and not t.done()) or (lk is not None and lk[0].locked())


def progress() -> dict:
    items = store.list_items()
    q = [i for i in items if i["status"] in ("approved", "sending")]
    start = store.get_state("batch_started_at") or ""
    batch = [i for i in items if i["approved_at"] and i["approved_at"] >= start]
    sent = sum(1 for i in batch if i["status"] in ("sent", "replied", "bounced"))
    lim = {t: {"limit": daily_limit(t), "sent": store.count_sent_today(t), "remaining": remaining_today(t)}
           for t in DAILY_KEY}
    retry = email_retry()
    last_sent = max((i["sent_at"] for i in items
                     if i["type"] == "email" and i["status"] in ("sent", "replied", "bounced") and i["sent_at"]),
                    default="")
    if retry and any(i["type"] == "email" for i in q):
        next_at = retry.get("next_attempt_at") or ""
    else:
        next_at = _next_send.get(_uid(), "")
    return {"sent": sent, "total": sent + len(q) + sum(1 for i in batch if i["status"] == "failed"),
            "queued": len(q), "running": _running(),
            "limits": lim, "linkedin_pause": linkedin_pause(),
            "note_quota_exhausted": bool(store.get_state("linkedin_note_quota")),
            "login_wall": bool(store.get_state("linkedin_login_wall")),
            "email_retry": retry if any(i["type"] == "email" for i in q) else None,
            "next_send_at": next_at, "last_sent_at": last_sent}
