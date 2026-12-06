# -*- coding: utf-8 -*-
"""把 mtop 搜索响应解析成统一条目。

闲鱼的响应结构会变（字段名、层级都不稳定），所以这里不做「强绑定 schema」，
而是：先按已知主路径取，再退化到全树扫描兜底，最后统一归一化。
"""
from __future__ import annotations

import re
import time

ID_KEYS = ("itemId", "itemid", "item_id", "id")
TITLE_KEYS = ("title", "itemTitle", "name")
PRICE_KEYS = ("soldPrice", "price", "priceText", "displayPrice", "reservePrice")
NICK_KEYS = ("userNickName", "userNick", "nick", "sellerNick", "sellerName")
LOC_KEYS = ("city", "area", "location", "locationText", "region", "address", "poi", "userArea")
TIME_KEYS = ("createTime", "publishTime", "gmtCreate", "publishTs", "create", "firstPublishTime")
DESC_KEYS = ("content", "desc", "description", "detail", "itemDesc")

_PRICE_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _first(d, keys):
    if not isinstance(d, dict):
        return None
    for k in keys:
        v = d.get(k)
        if isinstance(v, (str, int, float)) and str(v).strip() not in ("", "0", "None"):
            return v
    return None


def parse_price(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, list):
        # 闲鱼把价格做成富文本：[{"text": "¥"}, {"text": "20"}]
        texts = "".join(str(s.get("text", "")) for s in value if isinstance(s, dict))
        m = _PRICE_RE.search(texts.replace(",", ""))
        return float(m.group()) if m else None
    if isinstance(value, dict):
        for k in ("price", "value", "amount", "priceText"):
            if k in value:
                got = parse_price(value[k])
                if got is not None:
                    return got
        return None
    m = _PRICE_RE.search(str(value).replace(",", ""))
    return float(m.group()) if m else None


def parse_ts(value) -> int | None:
    """统一成秒级时间戳。闲鱼常见毫秒。"""
    if value is None:
        return None
    try:
        n = float(str(value).strip())
    except Exception:
        return None
    if n <= 0:
        return None
    if n > 1e12:          # 毫秒
        n /= 1000.0
    if n < 946684800:     # 2000-01-01 之前，视为不可信
        return None
    return int(n)


def _walk_dicts(node, depth=0):
    """深度优先遍历所有 dict（限深度，防炸栈）。"""
    if depth > 8:
        return
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk_dicts(v, depth + 1)
    elif isinstance(node, list):
        for v in node[:200]:
            yield from _walk_dicts(v, depth + 1)


def _looks_like_item(d: dict) -> bool:
    if not isinstance(d, dict):
        return False
    has_id = any(k in d for k in ("itemId", "itemid", "item_id"))
    has_title = any(k in d for k in ("title", "itemTitle"))
    return has_id and has_title


def _normalize(box: dict, ex: dict | None, click: dict | None) -> dict | None:
    merged = {}
    for src in (box, ex or {}, (click or {}).get("args") or {}):
        if isinstance(src, dict):
            for k, v in src.items():
                merged.setdefault(k, v)

    item_id = _first(merged, ID_KEYS)
    if item_id is None:
        return None
    item_id = re.sub(r"\D", "", str(item_id))
    if not item_id:
        return None

    title = (_first(merged, TITLE_KEYS) or "").strip()
    if not title:
        return None

    detail = merged.get("detailParams") if isinstance(merged.get("detailParams"), dict) else {}
    loc = _first(merged, LOC_KEYS) or _first(detail, LOC_KEYS) or ""
    if isinstance(loc, dict):
        loc = loc.get("text") or loc.get("name") or ""

    desc = _first(merged, DESC_KEYS)
    desc = desc if isinstance(desc, str) else ""

    return {
        "item_id": item_id,
        "title": re.sub(r"\s+", " ", title)[:200],
        "price": parse_price(_first(merged, PRICE_KEYS) or _first(detail, PRICE_KEYS)),
        "pic": (_first(merged, ("picUrl", "pic", "image", "imageUrl", "picThumb")) or ""),
        "seller": (_first(merged, NICK_KEYS) or _first(detail, NICK_KEYS) or ""),
        "location": str(loc)[:60],
        "publish_ts": parse_ts(_first(merged, TIME_KEYS) or _first(detail, TIME_KEYS)),
        "desc": re.sub(r"\s+", " ", desc)[:600],
    }


def extract_items(payload: dict) -> list[dict]:
    """返回去重后的条目列表；对未知结构尽量兜底。"""
    out: list[dict] = []
    seen: set[str] = set()

    def push(rec):
        if rec and rec["item_id"] not in seen:
            seen.add(rec["item_id"])
            out.append(rec)

    data = payload.get("data") if isinstance(payload, dict) else None
    rows = data.get("resultList") if isinstance(data, dict) else None
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            item = ((row.get("data") or {}).get("item") or {}) if isinstance(row.get("data"), dict) else {}
            main = item.get("main") if isinstance(item, dict) else {}
            ex = (main or {}).get("exContent") if isinstance(main, dict) else None
            click = (main or {}).get("clickParam") if isinstance(main, dict) else None
            box = ex if isinstance(ex, dict) else item if isinstance(item, dict) else row
            push(_normalize(box, ex if isinstance(ex, dict) else None, click))

    if not out:
        for d in _walk_dicts(payload):
            if _looks_like_item(d):
                push(_normalize(d, None, None))

    for rec in out:
        rec["fetched_ts"] = int(time.time())
    return out


def extract_total(payload: dict) -> int | None:
    d = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(d, dict):
        for k in ("totalCount", "total", "totalNum"):
            v = d.get(k)
            if isinstance(v, (int, float)):
                return int(v)
    return None


def ret_ok(payload: dict) -> tuple[bool, str]:
    ret = payload.get("ret") if isinstance(payload, dict) else None
    if isinstance(ret, list) and ret:
        first = str(ret[0])
        return first.upper().startswith("SUCCESS"), first
    if isinstance(ret, str):
        return ret.upper().startswith("SUCCESS"), ret
    return False, "无 ret 字段"
