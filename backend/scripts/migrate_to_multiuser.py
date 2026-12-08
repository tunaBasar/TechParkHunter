"""Tek kullanıcılı kurulumu çok kullanıcılı yerleşime taşır (1 numaralı yönetici).

Kullanım (varsayılan KURU çalışma, hiçbir şey yazmaz):
    cd backend && uv run python -m scripts.migrate_to_multiuser --email a@b.c --name "Ad"
    ... --apply            # gerçekten uygula
Docker (uygulama durdurulmuşken):
    docker compose -f deploy/docker-compose.yml run --rm api \
        uv run --no-sync python -m scripts.migrate_to_multiuser --email a@b.c --name "Ad" --apply

Yapılanlar:
 1. Yedek: <DATA_DIR>/migration_backup/<zaman>/ (eski DB çevrimiçi yedeği + veri dizini tar.gz).
 2. shared.db kurulur; eski `auth_user` şifre özeti 1 numaralı yöneticiye taşınır (aynı şifre).
    Eski oturum belirteçleri ve MCP OAuth kayıtları 1 numaralı kullanıcıya bağlanarak
    ortak dosyaya alınır (telefon ve Claude bağlayıcısı yeniden giriş istemez).
 3. Eski veritabanı users/1/tph.db'ye KOPYALANIR (kaynak salt okunur; Docker'da /db volume'u
    olduğu gibi kalır), içinden ortak tablolar (auth_*, mcp_* OAuth) çıkarılır.
 4. Veri dizinindeki her şey (profil, Hayat Belgesi, paketler, outbox, browser_profile,
    yedekler...) users/1/ altına TAŞINIR. secret.key kökte kalır.
 5. Ana firma listesi (companies) ortak dosyaya kopyalanır; firma JSON'ları shared/companies'e.
İdempotent: ikinci çalıştırma hiçbir şeyi değiştirmez.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings  # noqa: E402
from app.platform import tenancy  # noqa: E402

KEEP_AT_ROOT = {"users", "shared.db", "shared.db-wal", "shared.db-shm", "shared.db-journal",
                "secret.key", "setup_code.txt", "migration_backup", "shared", "MIGRATED.json"}
SHARED_TABLES = ("auth_user", "auth_tokens", "mcp_clients", "mcp_pending", "mcp_codes", "mcp_tokens")
# Sunucu düzeyi sırlar: platform/push.py bunları ortak shared.db'den okur (VAPID kullanıcı başınadır).
SHARED_SECRET_NAMES = ("fcm_service_account",)
COMPANY_COLS = ("id", "name", "source", "source_name", "sector", "sector_tags", "description",
                "website", "contact_email", "detail_url", "scraped_at")


def raw(name: str):
    return object.__getattribute__(settings, "__dict__")[name]


def tables(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


class Plan:
    def __init__(self, apply: bool):
        self.apply = apply
        self.steps: list[str] = []

    def do(self, desc: str, fn=None):
        self.steps.append(desc)
        print(("UYGULA  " if self.apply else "PLAN    ") + desc)
        if self.apply and fn is not None:
            fn()


def run(email: str, name: str, apply: bool, password: str | None = None) -> dict:
    root = Path(raw("DATA_DIR")).resolve()
    src_db = Path(raw("DATABASE_URL")).resolve()
    shared = root / "shared.db"
    udir = root / "users" / "1"
    udb = udir / tenancy.USER_DB_NAME
    plan = Plan(apply)
    email = email.strip().lower()

    print(f"Kök veri dizini : {root}")
    print(f"Eski veritabanı : {src_db} ({'var' if src_db.exists() else 'YOK'})")

    already_user = False
    if shared.exists():
        c = sqlite3.connect(shared)
        try:
            if "users" in tables(c):
                already_user = c.execute("SELECT 1 FROM users WHERE id=1").fetchone() is not None
        finally:
            c.close()
    if already_user and udb.exists():
        leftovers = [p.name for p in root.iterdir() if p.name not in KEEP_AT_ROOT] if root.exists() else []
        if not leftovers:
            print("Zaten taşınmış: shared.db'de 1 numaralı kullanıcı ve users/1/tph.db mevcut. Değişiklik yok.")
            return {"changed": False, "steps": []}
        print(f"Uyarı: kökte taşınmamış öğeler var: {leftovers}")

    # --- eski şifre özeti -------------------------------------------------------
    pw_hash = None
    old_tokens: list[tuple] = []
    if src_db.exists():
        c = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
        try:
            t = tables(c)
            if "auth_user" in t:
                row = c.execute("SELECT password_hash FROM auth_user WHERE id=1").fetchone()
                pw_hash = row[0] if row else None
            if "auth_tokens" in t:
                old_tokens = c.execute("SELECT token_hash, created_at, expires_at FROM auth_tokens").fetchall()
        finally:
            c.close()
    if pw_hash is None and not already_user:
        if not password:
            raise SystemExit("Eski kurulumda şifre (auth_user) yok. --password ile yeni bir şifre ver.")
        from argon2 import PasswordHasher
        pw_hash = PasswordHasher().hash(password)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    bdir = root / "migration_backup" / stamp

    # 1) yedek
    def backup():
        from app.platform.backup import make_backup

        make_backup(bdir, db_path=str(src_db) if src_db.exists() else "", data_dir=root)
    if not already_user:
        plan.do(f"Yedek al: {bdir} (eski DB + veri dizini)", backup)

    # 2) ortak dosya + kullanıcı
    def shared_setup():
        tenancy.init_shared()
        from app.platform import auth

        auth.init()
        auth.insert_user(email, name, pw_hash, True, user_id=1)
        with tenancy.shared_connect() as sc:
            for th, created, exp in old_tokens:
                sc.execute("INSERT OR IGNORE INTO auth_tokens (token_hash, user_id, created_at, expires_at)"
                           " VALUES (?,?,?,?)", (th, 1, created, exp))
    if not already_user:
        plan.do(f"shared.db kur, 1 numaralı yönetici: {email} (eski şifre özeti korunur, "
                f"{len(old_tokens)} oturum belirteci taşınır)", shared_setup)

    # 3) kullanıcı veritabanı
    def copy_db():
        udir.mkdir(parents=True, exist_ok=True)
        s = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
        d = sqlite3.connect(str(udb))
        try:
            s.backup(d)
        finally:
            d.close()
            s.close()
        move_mcp_and_strip(udb)
    if src_db.exists() and not udb.exists():
        plan.do(f"Eski veritabanını kopyala: {src_db} -> {udb} (kaynak değişmez); sunucu düzeyi sırlar "
                f"({', '.join(SHARED_SECRET_NAMES)}) şifreli haliyle shared.db'ye", copy_db)

    # 4) veri dosyaları
    if root.exists():
        for p in sorted(root.iterdir()):
            if p.name in KEEP_AT_ROOT or p.resolve() == src_db:
                continue
            dest = udir / p.name
            if dest.exists():
                print(f"ATLA    {p.name}: users/1/ altında zaten var")
                continue
            plan.do(f"Taşı: {p} -> {dest}",
                    lambda p=p, dest=dest: (udir.mkdir(parents=True, exist_ok=True), shutil.move(str(p), str(dest))))

    # Veri dizini dışındaki eski kişisel dosyalar (yalnız kopya)
    for field, target in (("CV_PATH", udir / "profile" / "cv.pdf"),
                          ("CV_INVENTORY_PATH", udir / "profile" / "cv_inventory.yaml")):
        srcp = Path(str(raw(field))).expanduser()
        if not srcp.is_absolute():
            srcp = (Path.cwd() / srcp).resolve()
        try:
            inside = srcp.resolve().is_relative_to(root)
        except OSError:
            inside = False
        if srcp.exists() and not inside and not target.exists():
            plan.do(f"Kopyala ({field}): {srcp} -> {target}",
                    lambda s=srcp, t=target: (t.parent.mkdir(parents=True, exist_ok=True), shutil.copy2(s, t)))

    # 5) ana firma listesi
    def master():
        tenancy.init_shared()
        cols = ", ".join(COMPANY_COLS)
        c = sqlite3.connect(str(shared))
        try:
            c.execute("ATTACH DATABASE ? AS u", (str(udb),))
            if "companies" in {r[0] for r in c.execute("SELECT name FROM u.sqlite_master WHERE type='table'")}:
                c.execute(f"INSERT OR IGNORE INTO main.companies ({cols}) SELECT {cols} FROM u.companies")
            c.commit()
            c.execute("DETACH DATABASE u")
        finally:
            c.close()
        src = udir / "companies"
        if src.exists():
            dst = root / "shared" / "companies"
            dst.mkdir(parents=True, exist_ok=True)
            for f in src.glob("*.json"):
                if not (dst / f.name).exists():
                    shutil.copy2(f, dst / f.name)
    if not already_user:
        plan.do("Ana firma listesini ortak dosyaya kopyala (companies + shared/companies/*.json)", master)

    def marker():
        (root / "MIGRATED.json").write_text(json.dumps(
            {"migrated_at": datetime.now().isoformat(), "admin_email": email,
             "source_db": str(src_db), "backup": str(bdir)}, ensure_ascii=False, indent=1))
    if not already_user:
        plan.do("İşaret dosyası: MIGRATED.json", marker)

    if not apply:
        print("\nKuru çalışma: hiçbir şey değişmedi. Uygulamak için --apply ekle.")
    else:
        print("\nTamam. Eski veritabanı dosyası yerinde bırakıldı (yedek olarak).")
    return {"changed": bool(plan.steps) and apply, "steps": plan.steps}


def move_mcp_and_strip(udb: Path) -> None:
    """MCP OAuth kayıtlarını kullanıcı 1'e bağlayıp ortak dosyaya alır; ortak tabloları
    kullanıcı veritabanından çıkarır."""
    from app.mcp import store as mcp_store

    with tenancy.use_legacy():
        mcp_store.init()
    c = sqlite3.connect(str(udb))
    try:
        t = tables(c)
        with tenancy.shared_connect() as sc:
            if "mcp_clients" in t:
                for r in c.execute("SELECT client_id, data, created_at, last_used_at FROM mcp_clients"):
                    sc.execute("INSERT OR IGNORE INTO mcp_clients (client_id, data, created_at, last_used_at)"
                               " VALUES (?,?,?,?)", r)
            if "mcp_tokens" in t:
                for r in c.execute("SELECT token_hash, kind, client_id, family, scopes, resource, created_at,"
                                   " expires_at FROM mcp_tokens"):
                    sc.execute("INSERT OR IGNORE INTO mcp_tokens (token_hash, kind, client_id, family, scopes,"
                               " resource, created_at, expires_at, user_id) VALUES (?,?,?,?,?,?,?,?,1)", r)
        if "secrets" in t:
            # Şifreli değer olduğu gibi taşınır (aynı ana anahtar), kullanıcı kopyasından silinir.
            with tenancy.shared_connect() as sc:
                sc.execute("CREATE TABLE IF NOT EXISTS secrets (name TEXT PRIMARY KEY, value_enc BLOB NOT NULL,"
                           " updated_at TEXT NOT NULL)")
                for name in SHARED_SECRET_NAMES:
                    r = c.execute("SELECT name, value_enc, updated_at FROM secrets WHERE name=?", (name,)).fetchone()
                    if r:
                        sc.execute("INSERT OR IGNORE INTO secrets (name, value_enc, updated_at) VALUES (?,?,?)", r)
            for name in SHARED_SECRET_NAMES:
                c.execute("DELETE FROM secrets WHERE name=?", (name,))
        for name in SHARED_TABLES:
            if name in t:
                c.execute(f"DROP TABLE {name}")
        c.commit()
    finally:
        c.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--apply", action="store_true", help="Gerçekten uygula (varsayılan kuru çalışma)")
    ap.add_argument("--password", help="Eski kurulumda şifre yoksa yönetici şifresi")
    a = ap.parse_args(argv)
    if "@" not in a.email:
        raise SystemExit("Geçerli bir e-posta ver.")
    run(a.email, a.name, a.apply, a.password)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
