"""Sunucu yedeğini (data.tar.gz) yerel veri dizinine taşır.

Yerel yerleşim sunucudakiyle aynıdır (DATA_DIR/shared.db, shared/, logos/, users/1/...),
bu yüzden taşıma dosya kopyasıdır. Uygulama KAPALIYKEN çalışır:
  1. Mevcut yerel veri zaman damgalı bir kopyaya yedeklenir.
  2. Arşiv geçici dizine güvenli açılır (yol kaçışı ve bağlantılar reddedilir).
  3. users/<id> (tek kullanıcı, yerelde 1 olur), shared.db, shared/, logos/ kopyalanır;
     sunucuya özgü artıklar atlanır.
  4. Sunucu kasasının anahtarı yerelde yok: yerel anahtarla çözülemeyen sırlar silinir,
     adları "yeniden gir" listesinde raporlanır (değerleri asla).
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tarfile
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

LOCAL_USER_ID = 1
SKIP_NAMES = {"browser_profile", "browser_profile.lock", "migration_backup", "MIGRATED.json", "backups",
              "secret.key", "setup_code.txt", "setup_code", "server.json", "SingletonLock",
              "SingletonCookie", "SingletonSocket"}


class ImportErrorTPH(RuntimeError):
    pass


def _find_base(tmp: Path) -> Path:
    for cand in [tmp, *sorted(p for p in tmp.rglob("*") if p.is_dir())]:
        if (cand / "users").is_dir() or (cand / "shared.db").is_file():
            return cand
    raise ImportErrorTPH("Arşivde users/ ya da shared.db bulunamadı; bu bir TechParkHunter yedeği değil.")


def _ignore(_dir, names):
    return [n for n in names if n in SKIP_NAMES]


def _copy(src: Path, dst: Path) -> None:
    if src.is_dir():
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst, ignore=_ignore, symlinks=False)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _count(db: Path, table: str) -> int:
    if not db.is_file():
        return 0
    conn = sqlite3.connect(db)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def _drop_unreadable_secrets(db: Path, fernet) -> list[str]:
    from cryptography.fernet import InvalidToken

    if not db.is_file():
        return []
    conn = sqlite3.connect(db)
    dropped: list[str] = []
    try:
        try:
            rows = conn.execute("SELECT name, value_enc FROM secrets").fetchall()
        except sqlite3.Error:
            return []
        for name, enc in rows:
            try:
                fernet.decrypt(enc if isinstance(enc, bytes) else str(enc).encode())
            except (InvalidToken, ValueError, TypeError):
                conn.execute("DELETE FROM secrets WHERE name=?", (name,))
                dropped.append(name)
        conn.commit()
    finally:
        conn.close()
    return sorted(dropped)


def _ensure_user_row(shared_db: Path) -> None:
    from app.platform.tenancy import SHARED_SQL

    conn = sqlite3.connect(shared_db)
    try:
        for sql in SHARED_SQL:
            conn.execute(sql)
        conn.execute("DELETE FROM users WHERE id<>?", (LOCAL_USER_ID,))
        conn.execute("INSERT OR IGNORE INTO users (id, email, name, password_hash, is_admin, created_at)"
                     " VALUES (?,?,?,?,?,?)",
                     (LOCAL_USER_ID, "local@localhost", "", "", 1, datetime.now().isoformat()))
        conn.execute("UPDATE users SET password_hash='' WHERE id=?", (LOCAL_USER_ID,))
        # Sunucu oturumları yerelde anlamsız.
        for t in ("auth_tokens", "user_tokens", "invites"):
            try:
                conn.execute(f"DELETE FROM {t}")
            except sqlite3.Error:
                pass
        conn.commit()
    finally:
        conn.close()


def backup_existing(root: Path) -> Path | None:
    if not root.exists() or not any(root.iterdir()):
        return None
    dst = root.parent / f"{root.name}-yedek-{datetime.now():%Y%m%d-%H%M%S-%f}"
    shutil.copytree(root, dst, symlinks=True)
    return dst


_SERVER_PREFIX = PurePosixPath("/app/data")


def _server_relative(old: str, root: Path):
    """Kayıtlı CV yolunu köke göreli yola çevirir. Sunucu yolları POSIX'tir (her platformda
    PurePosixPath ile okunur); yerel mutlak yollar platformun kendi yoluyla. Güvensizse None."""
    if "\\" in old or PureWindowsPath(old).drive:
        local = Path(old)  # yerel Windows yolu
        if ".." in local.parts:
            return None
        if local.is_absolute() and local.is_relative_to(root):
            return local.relative_to(root)
        return None
    posix = PurePosixPath(old)
    if ".." in posix.parts:
        return None
    if posix.is_absolute():
        if posix.is_relative_to(_SERVER_PREFIX):
            return Path(*posix.relative_to(_SERVER_PREFIX).parts)
        local = Path(old)
        if local.is_absolute() and local.is_relative_to(root):
            return local.relative_to(root)
        return None
    return Path(*posix.parts)


def remap_cv_paths(root: Path) -> dict[str, int]:
    """Taşınan yerel DB'deki CV yollarını düzeltir, PDF içeriğini okumaz.

    Yalnız bilinen sunucu öneki ve köke göreli yollar eşlenir. Eksik ya da
    güvensiz hedefler olduğu gibi kalır. Uygulama kapalıyken çağrılmalıdır.
    """
    root = Path(root).resolve()
    counts = {"packets": 0, "applications": 0}
    db = root / "users" / str(LOCAL_USER_ID) / "tph.db"
    try:
        if not db.resolve().is_relative_to(root) or not db.is_file():
            return counts
    except (OSError, RuntimeError):
        return counts
    with closing(sqlite3.connect(db)) as conn:
        for table in counts:
            columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            if "cv_path" not in columns:
                continue
            rows = conn.execute(f"SELECT DISTINCT cv_path FROM {table} WHERE cv_path IS NOT NULL").fetchall()
            for (old,) in rows:
                if not isinstance(old, str) or not old or "\x00" in old:
                    continue
                relative = _server_relative(old, root)
                if relative is None:
                    continue
                try:
                    target = (root / relative).resolve()
                    if not target.is_relative_to(root) or not target.is_file():
                        continue
                except (OSError, RuntimeError, ValueError):
                    continue
                new = str(target)
                if new != old:
                    cursor = conn.execute(f"UPDATE {table} SET cv_path=? WHERE cv_path=?", (new, old))
                    counts[table] += cursor.rowcount
        conn.commit()
    return counts


def import_server_backup(archive: Path, root: Path) -> dict:
    from cryptography.fernet import Fernet

    from app.platform.secrets import load_master_key

    archive = Path(archive)
    if not archive.is_file():
        raise ImportErrorTPH(f"Arşiv bulunamadı: {archive}")
    root = Path(root)
    with tempfile.TemporaryDirectory(prefix="tph-import-") as td:
        tmp = Path(td)
        try:
            with tarfile.open(archive, "r:*") as tf:
                members = tf.getmembers()
                if any(m.issym() or m.islnk() or not (m.isfile() or m.isdir()) for m in members):
                    raise ImportErrorTPH("Arşiv bağlantı ya da özel dosya içeriyor; güvenlik için reddedildi.")
                if sum(m.size for m in members) > 10 * 1024**3:
                    raise ImportErrorTPH("Arşiv içeriği 10 GB sınırını aşıyor.")
                tf.extractall(tmp, members=members, filter="data")
        except (tarfile.TarError, OSError) as exc:
            raise ImportErrorTPH(f"Arşiv açılamadı: {exc}") from None
        base = _find_base(tmp)
        users = sorted(p for p in (base / "users").iterdir() if p.is_dir() and p.name.isdigit()) \
            if (base / "users").is_dir() else []
        src_user = next((p for p in users if p.name == str(LOCAL_USER_ID)), None)
        if src_user is None and len(users) == 1:
            src_user = users[0]
        if src_user is None:
            raise ImportErrorTPH("Arşivde taşınacak kullanıcı dizini (users/1) yok.")

        if not (src_user / "tph.db").is_file():
            raise ImportErrorTPH("Kullanıcı veritabanı (tph.db) yok.")
        try:
            with closing(sqlite3.connect(f"file:{src_user / 'tph.db'}?mode=ro", uri=True)) as c:
                if c.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ImportErrorTPH("Kullanıcı veritabanı bozuk.")
        except sqlite3.Error:
            raise ImportErrorTPH("Kullanıcı veritabanı açılamadı.") from None

        backup = backup_existing(root)
        root.mkdir(parents=True, exist_ok=True)
        _copy(src_user, root / "users" / str(LOCAL_USER_ID))
        # Önceki DB'nin WAL/SHM dosyaları yeni DB'ye uygulanmamalı.
        if (base / "shared.db").exists():
            for suffix in ("-wal", "-shm", "-journal"):
                (root / f"shared.db{suffix}").unlink(missing_ok=True)
        for name in ("shared.db", "shared.db-wal", "shared.db-shm", "shared", "logos"):
            if (base / name).exists():
                _copy(base / name, root / name)

    remap_cv_paths(root)
    shared_db = root / "shared.db"
    _ensure_user_row(shared_db)
    fernet = Fernet(load_master_key(root / "secret.key"))
    udb = root / "users" / str(LOCAL_USER_ID) / "tph.db"
    reenter = sorted(set(_drop_unreadable_secrets(udb, fernet)) | set(_drop_unreadable_secrets(shared_db, fernet)))
    profile = root / "users" / str(LOCAL_USER_ID) / "profile"
    return {
        "backup": str(backup) if backup else None,
        "user_from": src_user.name,
        "jobs": _count(udb, "jobs"),
        "applications": _count(udb, "applications"),
        "life_document": _count(udb, "knowledge_docs") > 0,
        "cv": (profile / "cv.pdf").is_file(),
        "reenter_secrets": reenter,
    }


def summary_text(r: dict) -> str:
    lines = [
        f"{r['jobs']} ilan, {r['applications']} başvuru taşındı.",
        f"Hayat Belgesi: {'var' if r['life_document'] else 'yok'}. CV: {'var' if r['cv'] else 'yok'}.",
    ]
    if r["backup"]:
        lines.append(f"Önceki yerel veri yedeklendi: {r['backup']}")
    if r["reenter_secrets"]:
        lines.append("Sunucu kasasındaki şu kayıtlar yerelde açılamaz, uygulamada yeniden gir: "
                     + ", ".join(r["reenter_secrets"]))
    return "\n".join(lines)


def to_json(r: dict) -> str:
    return json.dumps(r, ensure_ascii=False, indent=2)
