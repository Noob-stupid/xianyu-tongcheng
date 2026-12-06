# -*- coding: utf-8 -*-
r"""规则升级后，用本地数据重判一遍（不联网）：更新 kind / local_level / score，脏帖直接隐藏。

用法：python scripts\reclassify.py
"""
from __future__ import annotations

import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

from core import config as config_mod  # noqa: E402
from core.classify import classify as classify_kind  # noqa: E402
from core.classify import fold_bulk, seller_key, template_key  # noqa: E402
from core.filter_rules import evaluate, extract_district  # noqa: E402
from core.store import Store  # noqa: E402


def main() -> int:
    cfg = config_mod.load()
    region = (cfg.get("search") or {}).get("region") or {}
    server_filtered = bool((region.get("province") or region.get("city")
                            or region.get("area") or "").strip())
    store = Store(config_mod.DB_PATH)
    rows = store.conn.execute("SELECT * FROM items").fetchall()
    records, hidden = [], 0
    for row in rows:
        item = store._to_dict(row)
        ev = evaluate(item, cfg, assume_local=server_filtered)
        info = classify_kind(item, cfg)
        item.update({
            "district": extract_district(item.get("location") or "",
                                         item.get("title") or "", cfg),
            "local_level": ev["local_level"],
            "score": ev["score"],
            "reasons": ev["reasons"],
            "categories": ev["categories"] or item.get("categories") or [],
            "kind": info["kind"],
            "kind_reasons": info["reasons"],
            "seller_key": seller_key(item),
            "template_key": template_key(item),
        })
        if not ev["relevant"] or info["kind"] == "lead":
            hidden += 1
            store.set_hidden(item["item_id"], True)
        records.append(item)
    fold_bulk(records)
    store.upsert_many(records)
    print("重判 %d 条，其中判为引流/不相关 %d 条（库里仍保留，界面默认不显示）" % (len(records), hidden))
    print("统计：", store.stats())
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
