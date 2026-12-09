/**
 * Yan panel: giriş, akış, ilan detayı ("Aç ve doldur"), açık sekmenin doldurma durumu, kayıtlı cevaplar, Easy Apply onayı.
 * Doldurma akışı arka planda (src/lib/host.ts) yürür; panel durum görüntüsünü bağlantı üzerinden alır.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { api, getSession, jobScore, savedList, setSession, type JobSummary } from "../lib/api";
import { DEFAULT_SERVER, originPattern } from "../lib/domains";
import { PANEL_PORT, type PanelMsg } from "../lib/router";
import type { TabView } from "../lib/host";
import { scoreBand } from "../../../mobile/src/theme/tokens";

type Screen = "sekme" | "akis" | "cevaplar";
const ext: typeof chrome = (globalThis as any).browser ?? chrome;

async function ensureAllSites(): Promise<boolean> {
  try {
    if (await ext.permissions.contains({ origins: ["<all_urls>"] })) return true;
    return await ext.permissions.request({ origins: ["<all_urls>"] });
  } catch { return false; }
}

export default function App() {
  const [ready, setReady] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [email, setEmail] = useState<string | null>(null);
  const [screen, setScreen] = useState<Screen>("sekme");
  const [jobId, setJobId] = useState<string | null>(null);

  useEffect(() => {
    void getSession().then((s) => { setToken(s.token); setEmail(s.email); setReady(true); });
    const onCh = (ch: Record<string, chrome.storage.StorageChange>, area: string) => {
      if (area === "local" && ch.tph_session) { const s = ch.tph_session.newValue as any; setToken(s?.token ?? null); setEmail(s?.email ?? null); }
    };
    ext.storage.onChanged.addListener(onCh);
    return () => ext.storage.onChanged.removeListener(onCh);
  }, []);

  const bg = useBackground();

  if (!ready) return null;
  if (!token) return <Login />;

  return (
    <div className="app">
      <div className="top">
        <span className="brand">TechParkHunter</span>
        <span className="faint" title={email ?? ""}>{email}</span>
        <button className="btn small" onClick={async () => { await api.logout(); await setSession({ token: null }); }}>Çıkış</button>
      </div>
      <div className="tabs" role="tablist">
        {([["sekme", "Bu sekme"], ["akis", "Akış"], ["cevaplar", "Cevaplar"]] as [Screen, string][]).map(([k, t]) => (
          <button key={k} role="tab" className="tab" aria-selected={screen === k && !jobId} onClick={() => { setJobId(null); setScreen(k); }}>{t}</button>
        ))}
      </div>
      <div className="body">
        {jobId ? <JobDetail id={jobId} back={() => setJobId(null)} bg={bg} onOpened={() => { setJobId(null); setScreen("sekme"); }} />
          : screen === "sekme" ? <TabPanel bg={bg} openJob={setJobId} />
          : screen === "akis" ? <Feed openJob={setJobId} />
          : <Saved />}
      </div>
    </div>
  );
}

// ---- arka plan bağlantısı ve etkin sekme -------------------------------------------------------

type Bg = { view: TabView | null; tab: chrome.tabs.Tab | null; send(m: PanelMsg): void };

function useBackground(): Bg {
  const portRef = useRef<chrome.runtime.Port | null>(null);
  const tabRef = useRef<number | null>(null);
  const [view, setView] = useState<TabView | null>(null);
  const [tab, setTab] = useState<chrome.tabs.Tab | null>(null);

  const connect = useCallback(() => {
    const p = ext.runtime.connect({ name: PANEL_PORT });
    p.onMessage.addListener((m: any) => { if (m?.type === "state" && m.view?.tabId === tabRef.current) setView(m.view); });
    p.onDisconnect.addListener(() => { portRef.current = null; setTimeout(() => { connect(); watch(); }, 300); });
    portRef.current = p;
    return p;
  }, []);

  const send = useCallback((m: PanelMsg) => { (portRef.current ?? connect()).postMessage(m); }, [connect]);

  const watch = useCallback(async () => {
    // ?tab=<id>: panel ayrı sekmede açıldığında (uçtan uca test) izlenecek sekme sabitlenir.
    const pinned = Number(new URLSearchParams(location.search).get("tab"));
    const [t] = pinned ? [await ext.tabs.get(pinned).catch(() => undefined)] : await ext.tabs.query({ active: true, lastFocusedWindow: true });
    if (!t || t.id === undefined) return;
    if (tabRef.current !== t.id) setView(null);
    tabRef.current = t.id;
    setTab(t);
    send({ type: "watch", tabId: t.id });
  }, [send]);

  useEffect(() => {
    connect();
    void watch();
    const onAct = () => void watch();
    const onUpd = (id: number, info: { url?: string; status?: string; title?: string }) => { if (id === tabRef.current && (info.url || info.status === "complete" || info.title)) void watch(); };
    ext.tabs.onActivated.addListener(onAct);
    ext.tabs.onUpdated.addListener(onUpd);
    ext.windows?.onFocusChanged?.addListener(onAct);
    // Arka plan betiği panel açıkken uyumasın.
    const ping = setInterval(() => send({ type: "ping" }), 20000);
    return () => {
      clearInterval(ping);
      ext.tabs.onActivated.removeListener(onAct);
      ext.tabs.onUpdated.removeListener(onUpd);
      ext.windows?.onFocusChanged?.removeListener(onAct);
    };
  }, [connect, watch, send]);

  return { view, tab, send };
}

// ---- giriş -------------------------------------------------------------------------------------

function Login() {
  const [server, setServer] = useState(DEFAULT_SERVER);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { void getSession().then((s) => { setServer(s.server); if (s.email) setEmail(s.email); }); }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    const srv = server.trim().replace(/\/+$/, "");
    if (!/^https?:\/\//i.test(srv)) { setErr("Sunucu adresi http ya da https ile başlamalı."); return; }
    // Varsayılan dışındaki sunucu için izin gerekir (yalnız o adres).
    const pat = originPattern(srv);
    if (pat && srv !== DEFAULT_SERVER) {
      try {
        const has = await ext.permissions.contains({ origins: [pat] });
        if (!has && !(await ext.permissions.request({ origins: [pat] }))) { setErr("Bu sunucuya bağlanmak için izin gerekli."); return; }
      } catch { /* izin API'si yoksa dene */ }
    }
    setBusy(true);
    const r = await api.login(srv, email.trim(), password);
    setBusy(false);
    if (r.ok) { await setSession({ server: srv, token: r.data.token, email: r.data.user?.email ?? email.trim() }); return; }
    setErr(r.status === 401 ? "E-posta ya da şifre hatalı." : r.status === 429 ? "Çok fazla deneme. Biraz sonra tekrar dene." : r.status === 0 ? "Sunucuya ulaşılamadı." : r.detail || `Giriş olmadı. Sunucu ${r.status} döndü.`);
  };

  return (
    <div className="app">
      <div className="top"><span className="brand">TechParkHunter</span></div>
      <form className="body" onSubmit={submit}>
        <h1 className="h1">Giriş</h1>
        <label className="field"><span className="label">Sunucu</span><input className="input" name="server" value={server} onChange={(e) => setServer(e.target.value)} /></label>
        <label className="field"><span className="label">E-posta</span><input className="input" name="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
        <label className="field"><span className="label">Şifre</span><input className="input" name="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
        {err ? <div className="note err">{err}</div> : null}
        <button className="btn primary" type="submit" disabled={busy}>{busy ? "Giriş yapılıyor" : "Giriş yap"}</button>
      </form>
    </div>
  );
}

// ---- bu sekme ----------------------------------------------------------------------------------

const SOURCE_TR: Record<string, string> = { profile: "profil", adapter: "profil", saved: "kayıtlı", packet: "paket", server: "sunucu", ai: "sunucu" };

function TabPanel({ bg, openJob }: { bg: Bg; openJob(id: string): void }) {
  const v = bg.view;
  const tab = bg.tab;
  const url = v?.url || tab?.url || "";
  const web = /^https?:/i.test(url) || (!url && !!tab);
  const [saveState, setSaveState] = useState<{ busy: boolean; text?: string; jobId?: string; err?: boolean }>({ busy: false });
  const [permErr, setPermErr] = useState(false);

  useEffect(() => { setSaveState({ busy: false }); setPermErr(false); }, [tab?.id]);

  const fill = async () => {
    if (!tab?.id) return;
    const ok = await ensureAllSites();
    if (!ok) { setPermErr(true); return; }
    setPermErr(false);
    bg.send({ type: "arm", tabId: tab.id, url: tab.url || url });
  };

  const saveUrl = async () => {
    let u = url;
    if (!u && tab?.id !== undefined) {
      if (!(await ensureAllSites())) { setPermErr(true); return; }
      u = (await ext.tabs.get(tab.id)).url || "";
    }
    if (!/^https?:/i.test(u)) return;
    setSaveState({ busy: true });
    const r = await api.saveUrl(u, tab?.title);
    if (r.ok) setSaveState({ busy: false, text: r.data.created ? "İlan kaydedildi." : "Bu ilan zaten kayıtlı.", jobId: r.data.job_id });
    else setSaveState({ busy: false, err: true, text: r.status === 0 ? "Sunucuya ulaşılamadı." : r.detail || "İlan kaydedilemedi." });
  };

  if (!tab) return <p className="muted">Sekme bekleniyor.</p>;
  if (!web) return <p className="muted">Bu sekmede doldurulacak bir sayfa yok. Bir başvuru sayfası aç.</p>;

  const t = v?.totals;
  const matched = !!v?.jobId;
  return (
    <>
      <div className="section">
        <span className="label">Açık sekme</span>
        <div className="h2">{v?.job?.title || tab.title || url}</div>
        {v?.job?.company ? <div className="muted">{v.job.company}</div> : null}
        <div className="faint" style={{ wordBreak: "break-all" }}>{shortUrl(url)}</div>
      </div>

      {v?.ea && v.ea.k !== "idle" ? <EaCard v={v} bg={bg} /> : null}

      {v?.done ? (
        <div className={`note ${v.done.error ? "warn" : "ok"}`}>
          {v.done.error ?? (v.done.via === "easy_apply" ? "Easy Apply başvurusu kaydedildi." : v.done.duplicate ? "Başvuru zaten kayıtlıydı." : "Başvuru kaydedildi. İlan başvuruldu olarak işaretlendi.")}
          {v.savedEdited ? ` ${v.savedEdited} cevap kayıtlı cevaplara eklendi.` : ""}
        </div>
      ) : null}

      <div className="section">
        {!v?.armed ? (
          <>
            <button className="btn primary" onClick={() => void fill()}>Doldur</button>
            {t && t.frames ? <span className="muted">Bu sayfada form var.</span> : null}
          </>
        ) : v.preparing ? <span className="muted">Bilgiler hazırlanıyor.</span> : (
          <div className="row between">
            <div className="stat">
              <div><b data-testid="filled-count">{t?.filled ?? 0}</b><span className="muted">dolan</span></div>
              <div><b data-testid="missing-count">{t?.missing ?? 0}</b><span className="muted">eksik</span></div>
              {t && (t.filesOk || t.filesFailed) ? <div><b>{t.filesOk}/{t.filesOk + t.filesFailed}</b><span className="muted">dosya</span></div> : null}
            </div>
            <button className="btn small" onClick={() => void fill()}>Yeniden doldur</button>
          </div>
        )}
        {permErr ? <div className="note warn">Formu doldurmak için sitelere erişim izni gerekli.</div> : null}
        {v?.armed && t && !t.frames && !v.preparing ? <span className="muted">Sayfada form bulunamadı. Başvuru formunu açınca kendiliğinden doldurulur.</span> : null}
        {v?.notes.map((n) => <div key={n} className="note">{n}</div>)}
        {v?.engineErr ? <div className="note err">{v.engineErr}</div> : null}
        {v?.armed ? <div className="strip">Gönder'e sen bas. Uygulama göndermez.</div> : null}
      </div>

      {t && t.missingItems.length ? (
        <div className="section">
          <span className="label">Eksik alanlar</span>
          <ul className="missing">{t.missingItems.map((m) => <li key={`${m.frameId}:${m.key}`}>{m.label || m.key}{m.required ? " *" : ""}</li>)}</ul>
          <span className="faint">Sayfada sarı çerçeveyle işaretli.</span>
        </div>
      ) : null}

      {v && v.filled.length ? (
        <details className="section">
          <summary className="label">Dolan alanlar</summary>
          <ul className="missing">{v.filled.map((f, i) => <li key={i}>{f.label} <span className="faint">{SOURCE_TR[f.source] ?? f.source}</span></li>)}</ul>
        </details>
      ) : null}

      {v && (v.copyAnswers.length || v.coverLetter) ? (
        <div className="section">
          <span className="label">Kopyalanacak cevaplar</span>
          {v.coverLetter ? <Copyable title="Ön yazı" text={v.coverLetter} long /> : null}
          {v.copyAnswers.map((a, i) => <Copyable key={i} title={a.question} text={a.answer} />)}
        </div>
      ) : null}

      {!matched && v?.lookup !== "pending" ? (
        <div className="section">
          <span className="label">İlan</span>
          <span className="muted">Bu sekme kayıtlı bir ilanla eşleşmedi.</span>
          {saveState.text ? <div className={`note ${saveState.err ? "err" : "ok"}`}>{saveState.text} {saveState.jobId ? <button className="btn link" onClick={() => openJob(saveState.jobId!)}>İlana git</button> : null}</div> : null}
          {!saveState.jobId ? <button className="btn" disabled={saveState.busy} onClick={() => void saveUrl()}>İlan olarak kaydet</button> : null}
        </div>
      ) : matched ? <button className="btn link" onClick={() => openJob(v!.jobId!)}>İlanı gör</button> : null}
    </>
  );
}

function EaCard({ v, bg }: { v: TabView; bg: Bg }) {
  const s = v.ea;
  if (s.k === "idle") return null;
  if (s.k === "invalid" || s.k === "refused" || s.k === "done") {
    const cls = s.k === "done" && s.ok ? "ok" : s.k === "invalid" ? "warn" : "err";
    return (
      <div className={`note ${cls}`} data-testid="ea-note">
        {s.text} {s.k !== "done" ? <button className="btn link" onClick={() => bg.send({ type: "cancel_ea", tabId: v.tabId })}>Kapat</button> : null}
      </div>
    );
  }
  const busy = s.k === "approving" || s.k === "submitting";
  return (
    <div className="card ea" data-testid="ea-card">
      <div className="h2">Bu haliyle başvuruyorum</div>
      <div>{s.summary.company || v.job?.company || "Şirket bilinmiyor"}</div>
      <div className="muted">{s.summary.title || v.job?.title || ""}</div>
      <div className="faint">{s.summary.steps} adım, {s.summary.fields_filled} alan dolu{s.summary.cv_file ? `, CV: ${s.summary.cv_file}` : ""}</div>
      <div className="row">
        <button className="btn primary" disabled={busy} onClick={() => bg.send({ type: "approve", tabId: v.tabId })}>{s.k === "submitting" ? "Gönderiliyor" : s.k === "approving" ? "Onay alınıyor" : "Onayla"}</button>
        <button className="btn" disabled={busy} onClick={() => bg.send({ type: "cancel_ea", tabId: v.tabId })}>Vazgeç</button>
      </div>
    </div>
  );
}

function Copyable({ title, text, long }: { title: string; text: string; long?: boolean }) {
  const [done, setDone] = useState(false);
  return (
    <div className="qa">
      <div className="row between"><span className="title">{title}</span>
        <button className="btn small" onClick={() => { void navigator.clipboard.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); }); }}>{done ? "Kopyalandı" : "Kopyala"}</button>
      </div>
      {long ? <div className="pre">{text}</div> : <div className="muted">{text}</div>}
    </div>
  );
}

// ---- akış ve ilan ------------------------------------------------------------------------------

function Feed({ openJob }: { openJob(id: string): void }) {
  const [jobs, setJobs] = useState<JobSummary[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(async () => {
    setErr(null);
    const r = await api.jobs();
    if (!r.ok) { setErr(r.status === 0 ? "Sunucuya ulaşılamadı." : r.detail || "İlanlar alınamadı."); return; }
    const open = r.data.jobs.filter((j) => !["applied", "rejected", "archived", "skipped"].includes(j.status));
    open.sort((a, b) => (jobScore(b) ?? -1) - (jobScore(a) ?? -1));
    setJobs(open.slice(0, 40));
  }, []);
  useEffect(() => { void load(); }, [load]);
  if (err) return <div className="note err">{err} <button className="btn link" onClick={() => void load()}>Tekrar dene</button></div>;
  if (!jobs) return <span className="muted">Yükleniyor.</span>;
  if (!jobs.length) return <span className="muted">Uygun ilan yok.</span>;
  return (
    <div className="list">
      {jobs.map((j) => {
        const sc = jobScore(j);
        const why = j.ai_eval?.reason || j.ai_eval?.reasons?.[0] || "";
        return (
          <button key={j.id} className="item" onClick={() => openJob(j.id)}>
            <div className="row between"><span className="title">{j.title}</span>{sc !== null ? <span className={`score band-${scoreBand(sc)}`}>{sc}</span> : null}</div>
            <span className="muted">{[j.company, j.location].filter(Boolean).join(", ")}</span>
            {why ? <span className="faint">{why}</span> : null}
          </button>
        );
      })}
    </div>
  );
}

function JobDetail({ id, back, bg, onOpened }: { id: string; back(): void; bg: Bg; onOpened(): void }) {
  const [job, setJob] = useState<JobSummary | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { void api.job(id).then((r) => (r.ok ? setJob(r.data) : setErr(r.detail || "İlan alınamadı."))); }, [id]);
  const target = job ? job.apply_url || job.url : "";
  const open = async () => {
    if (!/^https?:/i.test(target)) return;
    if (!(await ensureAllSites())) { setErr("Formu doldurmak için sitelere erişim izni gerekli."); return; }
    bg.send({ type: "open", url: target, jobId: id });
    onOpened();
  };
  const sc = job ? jobScore(job) : null;
  return (
    <>
      <button className="btn link" onClick={back}>Geri</button>
      {err ? <div className="note err">{err}</div> : null}
      {!job ? (!err ? <span className="muted">Yükleniyor.</span> : null) : (
        <>
          <div className="section">
            <div className="row between"><h1 className="h1">{job.title}</h1>{sc !== null ? <span className={`score band-${scoreBand(sc)}`}>{sc}</span> : null}</div>
            <div className="muted">{[job.company, job.location].filter(Boolean).join(", ")}</div>
          </div>
          {job.ai_eval?.reason || job.ai_eval?.reasons?.length ? (
            <div className="section"><span className="label">Neden uygun</span><span>{job.ai_eval.reason || job.ai_eval.reasons!.join(" ")}</span></div>
          ) : null}
          <button className="btn primary" disabled={!/^https?:/i.test(target)} onClick={() => void open()}>Aç ve doldur</button>
          {job.status === "applied" ? <div className="note">Bu ilana başvurulmuş.</div> : null}
          {job.description ? <div className="section"><span className="label">İlan</span><div className="pre">{job.description}</div></div> : null}
        </>
      )}
    </>
  );
}

// ---- kayıtlı cevaplar --------------------------------------------------------------------------

function Saved() {
  const [items, setItems] = useState<{ id: number | string; question: string; value: string }[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [a, setA] = useState("");
  const load = useCallback(async () => {
    const r = await api.savedAnswers();
    if (r.ok) setItems(savedList(r.data)); else setErr(r.status === 404 ? "Sunucu kayıtlı cevapları desteklemiyor." : r.detail || "Cevaplar alınamadı.");
  }, []);
  useEffect(() => { void load(); }, [load]);
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!q.trim() || !a.trim()) return;
    const r = await api.saveAnswers([{ question: q.trim(), value: a.trim() }]);
    if (r.ok) { setQ(""); setA(""); void load(); } else setErr(r.status === 422 ? "Bu soru kaydedilemez." : r.detail || "Kaydedilemedi.");
  };
  return (
    <>
      <span className="muted">Formlarda aynı soru çıkınca bu cevaplar kullanılır.</span>
      {err ? <div className="note err">{err}</div> : null}
      <form className="section" onSubmit={add}>
        <input className="input" placeholder="Soru" value={q} onChange={(e) => setQ(e.target.value)} />
        <textarea className="input" placeholder="Cevap" rows={2} value={a} onChange={(e) => setA(e.target.value)} />
        <button className="btn" type="submit">Ekle</button>
      </form>
      {items === null ? <span className="muted">Yükleniyor.</span> : !items.length ? <span className="muted">Kayıtlı cevap yok.</span> : (
        <div className="list">{items.map((it) => <SavedRow key={it.id} it={it} reload={load} />)}</div>
      )}
    </>
  );
}

function SavedRow({ it, reload }: { it: { id: number | string; question: string; value: string }; reload(): Promise<void> }) {
  const [edit, setEdit] = useState(false);
  const [val, setVal] = useState(it.value);
  return (
    <div className="qa">
      <div className="row between"><span className="title">{it.question}</span>
        <span className="row">
          <button className="btn small" onClick={() => setEdit((x) => !x)}>{edit ? "Vazgeç" : "Düzenle"}</button>
          <button className="btn small" onClick={async () => { await api.deleteAnswer(it.id); await reload(); }}>Sil</button>
        </span>
      </div>
      {edit ? (
        <div className="row"><input className="input" value={val} onChange={(e) => setVal(e.target.value)} />
          <button className="btn small primary" onClick={async () => { await api.patchAnswer(it.id, val); setEdit(false); await reload(); }}>Kaydet</button></div>
      ) : <span className="muted">{it.value}</span>}
    </div>
  );
}

function shortUrl(u: string) { try { const x = new URL(u); return x.hostname + (x.pathname.length > 1 ? x.pathname : ""); } catch { return u; } }
