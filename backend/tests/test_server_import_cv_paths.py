"""CV yolu taşıma testleri yalnız geçici, sahte veriler kullanır."""
import sqlite3
from contextlib import closing

import pytest

from app.platform.server_import import remap_cv_paths


def make_db(root, values, tables=("packets", "applications")):
    db = root / "users/1/tph.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn:
        for table in tables:
            conn.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, cv_path TEXT)")
            conn.executemany(f"INSERT INTO {table} (cv_path) VALUES (?)", [(v,) for v in values])
        conn.commit()
    return db


def paths(db, table):
    with closing(sqlite3.connect(db)) as conn:
        return [r[0] for r in conn.execute(f"SELECT cv_path FROM {table} ORDER BY id")]


def test_both_tables_existing_files_and_idempotency(tmp_path):
    root = tmp_path / "local"
    pdf = root / "users/1/packets/deniz.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"fake pdf")
    values = ["/app/data/users/1/packets/deniz.pdf"] * 10
    values += ["users/1/packets/deniz.pdf", str(pdf), "", None]
    db = make_db(root, values)
    assert remap_cv_paths(root) == {"packets": 11, "applications": 11}
    for table in ("packets", "applications"):
        assert paths(db, table) == [str(pdf)] * 12 + ["", None]
    assert remap_cv_paths(root) == {"packets": 0, "applications": 0}


def test_missing_directory_traversal_and_symlinks_unchanged(tmp_path):
    root = tmp_path / "local"
    root.mkdir()
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"fake")
    (root / "link.pdf").symlink_to(outside)
    (root / "loop.pdf").symlink_to("loop.pdf")
    (root / "folder").mkdir()
    values = ["/app/data/missing.pdf", "/app/data/folder", "/app/data/link.pdf",
              "link.pdf", "loop.pdf", "../outside.pdf", "/app/data/../outside.pdf",
              str(outside), "/app/database/outside.pdf", "bad\x00.pdf", "", None]
    db = make_db(root, values)
    assert remap_cv_paths(root) == {"packets": 0, "applications": 0}
    for table in ("packets", "applications"):
        assert paths(db, table) == values


def test_missing_db_is_not_created(tmp_path):
    assert remap_cv_paths(tmp_path) == {"packets": 0, "applications": 0}
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("table", ["packets", "applications"])
def test_missing_table_or_column(tmp_path, table):
    db = make_db(tmp_path, [], tables=(table,))
    with closing(sqlite3.connect(db)) as conn:
        other = "applications" if table == "packets" else "packets"
        conn.execute(f"CREATE TABLE {other} (id INTEGER PRIMARY KEY)")
        conn.commit()
    assert remap_cv_paths(tmp_path) == {"packets": 0, "applications": 0}


def test_database_symlink_outside_root_is_not_opened(tmp_path):
    outside = tmp_path / "outside"
    db = make_db(outside, ["unchanged"])
    root = tmp_path / "local"
    target = root / "users/1/tph.db"
    target.parent.mkdir(parents=True)
    target.symlink_to(db)
    assert remap_cv_paths(root) == {"packets": 0, "applications": 0}
    assert paths(db, "packets") == ["unchanged"]


def test_import_calls_remap(tmp_path):
    import tarfile

    from app.platform.server_import import import_server_backup

    source = tmp_path / "source"
    old = "/app/data/users/1/packets/deniz.pdf"
    make_db(source, [old])
    pdf = source / "users/1/packets/deniz.pdf"
    pdf.parent.mkdir()
    pdf.write_bytes(b"fake pdf")
    archive = tmp_path / "backup.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(source / "users", arcname="users")
    root = tmp_path / "destination"
    import_server_backup(archive, root)
    for table in ("packets", "applications"):
        assert paths(root / "users/1/tph.db", table) == [str(root / "users/1/packets/deniz.pdf")]


def test_server_paths_are_posix_on_any_platform(tmp_path):
    from app.platform.server_import import _server_relative

    root = tmp_path
    assert _server_relative("/app/data/users/1/packets/a.pdf", root).parts == ("users", "1", "packets", "a.pdf")
    assert _server_relative("users/1/packets/a.pdf", root).parts == ("users", "1", "packets", "a.pdf")
    assert _server_relative("/app/data/../etc/x.pdf", root) is None
    assert _server_relative("/baska/yer/a.pdf", root) is None
    assert _server_relative(r"C:\baska\a.pdf", root) is None
