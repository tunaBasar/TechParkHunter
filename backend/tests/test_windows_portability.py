"""Windows dallarının Linux'ta sınanması (monkeypatch)."""
import asyncio
import sys
import types

import pytest

from app.ai.providers import cli
from app.automation import browser
from app.mcp import app_api


def test_env_keys_include_windows():
    for k in ("SYSTEMROOT", "COMSPEC", "PATHEXT", "APPDATA", "LOCALAPPDATA", "USERPROFILE",
              "TEMP", "TMP", "HOMEDRIVE", "HOMEPATH", "PROGRAMDATA", "WINDIR"):
        assert k in cli._BASE_ENV_KEYS


def test_clean_env_copies_only_present(monkeypatch):
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    monkeypatch.delenv("PROGRAMDATA", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    env = cli._clean_env({})
    assert env["SYSTEMROOT"] == r"C:\Windows"
    assert "PROGRAMDATA" not in env and "ANTHROPIC_API_KEY" not in env


def test_build_argv_windows_cmd(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert cli._build_argv(r"C:\n\claude.CMD", ["claude", "-p"]) == [
        "cmd", "/c", r"C:\n\claude.CMD", "-p"]
    assert cli._build_argv(r"C:\n\codex.exe", ["codex", "exec"]) == [r"C:\n\codex.exe", "exec"]


def test_build_argv_posix_unchanged(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert cli._build_argv("/usr/bin/claude", ["claude", "-p"]) == ["claude", "-p"]


def test_detach_kwargs(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert app_api._detach_kwargs() == {"start_new_session": True}
    monkeypatch.setattr(sys, "platform", "win32")
    for n, v in (("CREATE_NEW_PROCESS_GROUP", 1), ("DETACHED_PROCESS", 8),
                 ("CREATE_NO_WINDOW", 0x08000000)):
        monkeypatch.setattr(app_api.subprocess, n, v, raising=False)
    assert app_api._detach_kwargs() == {"creationflags": 1 | 8 | 0x08000000}


def test_msvcrt_lock_helpers(monkeypatch, tmp_path):
    calls = []
    fake = types.SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, locking=lambda fd, m, n: calls.append((m, n)))
    monkeypatch.setattr(browser, "fcntl", None)
    monkeypatch.setattr(browser, "msvcrt", fake)
    fd = browser.os.open(tmp_path / "l", browser.os.O_CREAT | browser.os.O_RDWR)
    try:
        browser._try_lock(fd)
        browser._unlock(fd)
        assert calls == [(2, 1), (0, 1)]

        def busy(fd, m, n):
            raise OSError("locked")
        fake.locking = busy
        with pytest.raises(BlockingIOError):
            browser._try_lock(fd)
        browser._unlock(fd)  # hata yutulur
    finally:
        browser.os.close(fd)


def test_posix_lock_conflict(tmp_path):
    async def go():
        fd = await browser._acquire_file_lock(tmp_path / "p.lock", 1)
        with pytest.raises(browser.BrowserBusy):
            await browser._acquire_file_lock(tmp_path / "p.lock", 0.1)
        browser._unlock(fd)
        browser.os.close(fd)
    asyncio.run(go())


def test_pid_alive_never_uses_os_kill_on_windows(monkeypatch):
    """Windows'ta os.kill(pid, 0) Ctrl+C gönderir; canlılık denetimi onu çağırmamalı."""
    import os

    from app.automation import browser

    assert browser.pid_alive(os.getpid()) is True
    assert browser.pid_alive(0) is False
    called = []
    monkeypatch.setattr(browser.sys, "platform", "win32")
    monkeypatch.setattr(browser.os, "kill", lambda *a: called.append(a))

    class FakeKernel:
        def OpenProcess(self, *a):
            return 0

    import ctypes
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: FakeKernel(), raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 87, raising=False)
    assert browser.pid_alive(12345) is False and called == []
