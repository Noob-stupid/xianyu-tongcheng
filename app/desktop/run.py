# -*- coding: utf-8 -*-
r"""桌面端启动器：起本地服务 + 打开浏览器。

用法：
    python app\desktop\run.py            # 默认 http://127.0.0.1:8787
    python app\desktop\run.py --port 9000 --no-browser
"""
from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from core import config as config_mod  # noqa: E402
from core.service import Service  # noqa: E402
from server.http_api import serve  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="望都同城求助（闲鱼检索）本地版")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    config_mod.DATA_DIR.mkdir(parents=True, exist_ok=True)
    service = Service()
    httpd = serve(service, args.host, args.port)
    url = f"http://{args.host}:{args.port}/"
    print("=" * 52)
    print("  望都同城求助 · 本地版已启动")
    print(f"  地址：{url}")
    print(f"  数据：{config_mod.DATA_DIR}")
    print("  关闭窗口或 Ctrl+C 结束")
    print("=" * 52)
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
