import os
import socket

from app.automation.browser import clear_stale_singleton


def _mk(p, target):
    os.symlink(target, p / "SingletonLock")
    os.symlink("x", p / "SingletonCookie")
    os.symlink("y", p / "SingletonSocket")


def test_other_host_removed(tmp_path):
    _mk(tmp_path, "otherhost-12")
    assert clear_stale_singleton(tmp_path)
    assert not any(os.path.lexists(tmp_path / n) for n in
                   ("SingletonLock", "SingletonCookie", "SingletonSocket"))


def test_same_host_dead_pid_removed(tmp_path):
    _mk(tmp_path, f"{socket.gethostname()}-999999999")
    assert clear_stale_singleton(tmp_path)
    assert not os.path.lexists(tmp_path / "SingletonLock")


def test_same_host_live_pid_kept(tmp_path):
    _mk(tmp_path, f"{socket.gethostname()}-{os.getpid()}")
    assert not clear_stale_singleton(tmp_path)
    assert os.path.lexists(tmp_path / "SingletonLock")
    assert os.path.lexists(tmp_path / "SingletonCookie")


def test_no_lock_noop(tmp_path):
    assert not clear_stale_singleton(tmp_path)
