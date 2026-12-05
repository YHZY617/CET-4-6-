"""Choose a free local port, or notice that this app is already answering."""

from __future__ import annotations

import socket
import urllib.request

PREFERRED_PORT = 47281
PORT_SPAN = 30


def health_ok(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.6) as resp:
            body = resp.read(200)
    except Exception:
        return False
    return b"ok" in body


def can_bind(host: str, port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind((host, port))
    except OSError:
        return False
    return True


def choose_port(host: str, preferred: int, *, strict: bool) -> tuple[int, bool]:
    """Return (port, already_running).

    already_running means this app is already answering /api/health on that port.
    """
    if health_ok(preferred):
        return preferred, True
    candidates = [preferred] if strict else range(preferred, preferred + PORT_SPAN)
    for port in candidates:
        if port != preferred and health_ok(port):
            continue
        if can_bind(host, port):
            return port, False
    if strict:
        raise SystemExit(f"端口 {preferred} 已被占用。可以关掉占用它的程序，或换一个端口再启动。")
    raise SystemExit(f"从 {preferred} 起没有找到空闲端口。")
