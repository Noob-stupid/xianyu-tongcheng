# -*- coding: utf-8 -*-
"""闲鱼跳转链接生成：网页版 / App Scheme / Android Intent（APK 阶段用）。"""
from __future__ import annotations

from urllib.parse import quote

WEB_BASE = "https://www.goofish.com/item"
APP_SCHEME_TPL = "fleamarket://item?id={item_id}&flutter=true&ignoreMiddle=true"
ANDROID_PKG = "com.taobao.idlefish"


def web_url(item_id: str) -> str:
    return f"{WEB_BASE}?id={quote(str(item_id), safe='')}"


def app_url(item_id: str) -> str:
    return APP_SCHEME_TPL.format(item_id=quote(str(item_id), safe=""))


def android_intent(item_id: str) -> str:
    """APK 内用：优先拉起闲鱼 App，未安装则回落网页。"""
    fallback = quote(web_url(item_id), safe="")
    return (
        f"intent://item?id={quote(str(item_id), safe='')}"
        f"#Intent;scheme=fleamarket;package={ANDROID_PKG};"
        f"S.browser_fallback_url={fallback};end"
    )


def is_valid_item_id(item_id: str) -> bool:
    return bool(item_id) and str(item_id).isdigit()
