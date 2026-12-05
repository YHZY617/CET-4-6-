"""在本机启动四六级练习。"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.listen import PREFERRED_PORT, choose_port, health_ok


def _open_browser(url: str, port: int) -> None:
    for _ in range(80):
        if health_ok(port):
            break
        time.sleep(0.15)
    else:
        print(f"浏览器没有自动打开。请自己访问  {url}")
        return
    if os.name == "nt":
        os.startfile(url)  # noqa: S606 - open the local study page
        return
    import webbrowser

    webbrowser.open(url)


def main() -> None:
    os.chdir(ROOT)
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    host = os.environ.get("CET_HOST", "127.0.0.1")
    raw_port = os.environ.get("CET_PORT", "").strip()
    if raw_port:
        preferred = int(raw_port)
        strict = True
    else:
        preferred = PREFERRED_PORT
        strict = False
    port, running = choose_port(host, preferred, strict=strict)
    shown = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    url = f"http://{shown}:{port}"
    print()
    print("四六级练习")
    if running:
        print(f"已经在运行。在浏览器打开  {url}")
    else:
        print(f"在浏览器打开  {url}")
        print("按 Ctrl+C 停止。错题、试卷和词表都在 data 文件夹里。")
    print()
    if os.environ.get("CET_OPEN_BROWSER") == "1":
        threading.Thread(target=_open_browser, args=(url, port), daemon=True).start()
    if running:
        return
    uvicorn.run("app.main:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
