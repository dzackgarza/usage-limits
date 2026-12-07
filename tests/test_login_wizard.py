"""Tests for the interactive login wizard boundary."""

from __future__ import annotations

import errno
import os
import pty
import re
import select
import signal
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import requests


def test_openmath_login_is_available_from_cli() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "usage_limits", "login", "openmath", "--help"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "openmath" in result.stdout


def test_login_wizard_invokes_real_gum_and_routes_correctly() -> None:
    """Test the login wizard by driving the real gum executable via a PTY."""
    env = os.environ.copy()
    env["BROWSER"] = "true"
    env["TERM"] = "xterm-256color"

    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(
            sys.executable, [sys.executable, "-u", "-m", "usage_limits", "login"], env
        )

    output = b""
    redirect = None
    deadline = time.monotonic() + 20.0
    child_exited = False
    sent_selection = False
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.1)
            if ready:
                try:
                    chunk = os.read(fd, 1024)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                output += chunk
                out_str = output.decode("utf-8", errors="ignore")
                if (
                    not sent_selection
                    and "Select a provider to login:" in out_str
                    and "codex" in out_str
                ):
                    os.write(fd, b"\x1b[B\r")
                    sent_selection = True

                if redirect is None:
                    redirect = _deny_authorization(out_str)

            waited_pid, _ = os.waitpid(pid, os.WNOHANG)
            if waited_pid:
                child_exited = True
                break
        else:
            raise AssertionError(f"Timed out waiting for login wizard: {output!r}")
    finally:
        os.close(fd)
        if not child_exited:
            waited_pid, _ = os.waitpid(pid, os.WNOHANG)
            if waited_pid == 0:
                os.kill(pid, signal.SIGTERM)
                os.waitpid(pid, 0)

    full_output = output.decode("utf-8", errors="ignore")
    ansi_stripped_output = re.sub(r"\x1b\[[0-9;]*m", "", full_output)
    assert redirect is not None, f"No authorization URL: {full_output}"
    assert "Logging in to OpenAI Codex..." in full_output
    assert "RuntimeError: OAuth error: access_denied" in ansi_stripped_output


def _deny_authorization(output: str) -> urllib.parse.ParseResult | None:
    """Deny the authorization only after its complete URL arrives over the PTY."""
    for line in output.split("\n")[:-1]:
        if "http" not in line or "redirect_uri=" not in line:
            continue
        query = urllib.parse.parse_qs(urllib.parse.urlparse(line.strip()).query)
        redirect = urllib.parse.urlparse(query["redirect_uri"][0])
        assert redirect.scheme == "http"
        assert redirect.hostname in ("localhost", "127.0.0.1")
        assert redirect.port == 1455
        assert redirect.path == "/auth/callback"
        response = requests.get(
            f"http://127.0.0.1:{redirect.port}{redirect.path}",
            params={"error": "access_denied", "state": query["state"][0]},
            timeout=5,
        )
        response.raise_for_status()
        return redirect
    return None


def test_login_wizard_fails_loudly_when_gum_missing(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["PATH"] = str(tmp_path)

    result = subprocess.run(
        [sys.executable, "-m", "usage_limits", "login"],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    stderr = re.sub(r"\x1b\[[0-9;]*m", "", result.stderr)
    assert "Traceback" in stderr and "most recent call last" in stderr
    assert "FileNotFoundError" in stderr
