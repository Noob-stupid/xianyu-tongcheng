# -*- coding: utf-8 -*-
r"""手动跑一轮同城抓取（用于验证/排障，不开界面）。

用法：
    python scripts\run_once.py            # 用配置里的关键词与地区
    python scripts\run_once.py 上门喂猫    # 临时换关键词
"""
from __future__ import annotations

import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

from core import config as config_mod  # noqa: E402
from core.fetcher import Fetcher  # noqa: E402
from core.store import Store  # noqa: E402


def main() -> int:
    cfg = config_mod.load()
    kw = [sys.argv[1]] if len(sys.argv) > 1 else None
    region = (cfg.get("search") or {}).get("region") or {}
    print("地区筛选:", region, "| 关键词:", kw or cfg["search"]["keywords"])
    store = Store(config_mod.DB_PATH)
    f = Fetcher(cfg, store, on_step=lambda i: print("  ..", i), )
    summary = f.run(keywords=kw)
    print("\n抓取 %d 条 / 通过筛选 %d 条 / 新增 %d 条 / 补全 %d 条"
          % (summary["fetched"], summary["relevant"], summary["added"], summary["enriched"]))
    for err in summary["errors"]:
        print("  ! ", err)
    rows = store.query(limit=10)
    print("\n库内共 %d 条，最新 10 条：" % rows["total"])
    for it in rows["items"]:
        print("  [%s] %s | %s | %s" % (it["local_level"], (it["title"] or "")[:34],
                                       it["price"], it["location"]))
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
