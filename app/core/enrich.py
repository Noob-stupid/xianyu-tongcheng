# -*- coding: utf-8 -*-
"""详情补全：列表接口只给「省份」，详情接口才给发布城市和发布时间。

- 列表：exContent.area（省）、title、detailParams.soldPrice
- 详情：data.sellerDO.publishCity（市）、data.itemDO.GMT_CREATE_DATE_KEY（发布时间）
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .mtop import MtopClient, MtopError
from .parse import parse_price, parse_ts

DETAIL_API = "mtop.taobao.idle.awesome.detail"
CN_TZ = timezone(timedelta(hours=8))


def parse_gmt(text) -> int | None:
    """'2026-12-05 13:40:19'（北京时间）-> 秒级时间戳。"""
    if not isinstance(text, str) or not text.strip():
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(text.strip(), fmt).replace(tzinfo=CN_TZ)
            return int(dt.timestamp())
        except ValueError:
            continue
    return parse_ts(text)


def fetch_detail(client: MtopClient, item_id: str) -> dict:
    """取单条详情；失败返回 {}，不抛异常（补全只是增强，不能把整轮抓取搞挂）。"""
    try:
        resp = client.call(DETAIL_API, {"itemId": str(item_id)})
    except MtopError:
        return {}
    data = resp.get("data") or {}
    seller = data.get("sellerDO") or {}
    item = data.get("itemDO") or {}
    return {
        "publish_city": (seller.get("publishCity") or seller.get("city") or "").strip(),
        "seller_city": (seller.get("city") or "").strip(),
        "publish_ts": parse_gmt(item.get("GMT_CREATE_DATE_KEY")),
        "price": parse_price(item.get("soldPrice")),
    }
