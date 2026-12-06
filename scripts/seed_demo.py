# -*- coding: utf-8 -*-
r"""开发用假数据：只往 FISH_MSGET_DATA 指定的目录里塞几条样本，方便调界面。

用法：
    set FISH_MSGET_DATA=E:\fish-msget\.demo  &&  python scripts\seed_demo.py
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

from core import config as config_mod  # noqa: E402
from core import deeplink  # noqa: E402
from core.store import Store  # noqa: E402

SAMPLES = [
    ("宠物喂养", "county", 92, 30, "望都县城 上门喂猫 三天 有偿", "小鱼干", "保定 望都", ["上门喂养", "喂猫"]),
    ("接送孩子", "county", 88, 50, "望都 每天接送孩子上下学 一周 有偿", "小城故事", "保定 望都", ["接送孩子"]),
    ("汽车保养", "county", 84, 0, "望都 帮忙换机油 保养一次 自带材料也行", "老李修车", "保定 望都", ["保养"]),
    ("汽车检测", "city", 71, 120, "保定望都 帮忙跑一趟验车 年检 有偿代办", "车检小助手", "保定", ["验车", "年检"]),
    ("跑腿代办", "county", 86, 20, "望都 代排队去医院取报告 急 有偿", "阿白", "保定 望都", ["代排队", "跑腿"]),
    ("宠物喂养", "city", 63, 40, "保定市区 帮忙上门喂狗 两天", "wowo", "保定", ["喂狗"]),
    ("家政维修", "county", 80, 60, "望都 家里水管漏水 找师傅上门修一下", "桃桃", "保定 望都", ["修水管", "维修"]),
    ("跑腿代办", "county", 78, 15, "望都 帮忙代买两盒药送到小区门口", "南街老王", "保定 望都", ["代买", "帮忙"]),
]


def svg_thumb(seed_text: str) -> str:
    h = sum(ord(c) * (i + 7) for i, c in enumerate(seed_text)) % 360
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="160">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="hsl(%d,72%%,72%%)"/>'
        '<stop offset="1" stop-color="hsl(%d,66%%,52%%)"/></linearGradient></defs>'
        '<rect width="160" height="160" fill="url(#g)"/></svg>' % (h, (h + 40) % 360)
    )
    from urllib.parse import quote
    return "data:image/svg+xml;charset=utf-8," + quote(svg)


def main() -> int:
    config_mod.DATA_DIR.mkdir(parents=True, exist_ok=True)
    store = Store(config_mod.DB_PATH)
    now = int(time.time())
    records = []
    for i, (cat, level, score, price, title, seller, loc, hits) in enumerate(SAMPLES):
        iid = str(780000000000 + i * 137)
        records.append({
            "item_id": iid,
            "title": title,
            "price": float(price),
            "pic": svg_thumb(title),
            "seller": seller,
            "location": loc,
            "publish_ts": now - int(3600 * (1.5 + i * 2.3)),
            "url": deeplink.web_url(iid),
            "app_url": deeplink.app_url(iid),
            "categories": [cat],
            "hits": hits,
            "local_level": level,
            "score": score,
            "reasons": ["匹配 " + cat, "望都" if level == "county" else "保定"],
            "keyword": hits[0],
            "desc": title,
        })
    print(store.upsert_many(records))
    print("数据目录：", config_mod.DATA_DIR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
