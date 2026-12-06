# -*- coding: utf-8 -*-
"""路由表（无传输层依赖）：桌面 HTTP 与 Android 桥共用同一份实现。

刻意不 import http.server —— APK 里 Chaquopy 的 stdlib 子集不该被桌面专属模块拖累。
"""
from __future__ import annotations

from . import deeplink


class Router:
    def __init__(self, service):
        self.service = service
        self.routes = {
            ("GET", "/api/state"): self.get_state,
            ("GET", "/api/status"): self.get_status,
            ("GET", "/api/items"): self.get_items,
            ("GET", "/api/item"): self.get_item,
            ("POST", "/api/cookie"): self.post_cookie,
            ("POST", "/api/refresh"): self.post_refresh,
            ("POST", "/api/settings"): self.post_settings,
            ("POST", "/api/watch"): self.post_watch,
            ("POST", "/api/star"): self.post_star,
            ("POST", "/api/hide"): self.post_hide,
            ("POST", "/api/verdict"): self.post_verdict,
            ("POST", "/api/message/check"): self.post_message_check,
            ("GET", "/api/export"): self.get_export,
            ("GET", "/api/deeplink"): self.get_deeplink,
        }

    def dispatch(self, method: str, path: str, query: dict, body: dict):
        handler = self.routes.get((method, path))
        if not handler:
            return 404, {"ok": False, "error": "接口不存在：" + path}
        try:
            return handler(query or {}, body or {})
        except Exception as exc:  # noqa: BLE001 - 边界层兜底
            return 500, {"ok": False, "error": str(exc)}

    # ---------- GET ----------
    def get_state(self, query, body):
        return 200, {"ok": True, **self.service.state()}

    def get_status(self, query, body):
        return 200, {"ok": True, **self.service.status()}

    def get_items(self, query, body):
        hours = query.get("hours")
        minutes = query.get("minutes")
        data = self.service.list_items(
            q=query.get("q", ""),
            category=query.get("category", ""),
            hours=int(hours) if hours else None,
            minutes=int(minutes) if minutes else None,
            starred=query.get("starred") == "1",
            limit=int(query.get("limit") or 30),
            offset=int(query.get("offset") or 0),
            kind=query.get("kind", ""),
            district=query.get("district", ""),
            sort=query.get("sort") or "score",
            exclude_lead=query.get("leads", "0") != "1",
        )
        return 200, {"ok": True, **data}

    def get_item(self, query, body):
        iid = query.get("item_id", "")
        item = self.service.store.get(iid) if iid else None
        return 200, {"ok": True, "item": item}

    def get_export(self, query, body):
        return 200, self.service.export_csv()

    def get_deeplink(self, query, body):
        iid = query.get("item_id", "")
        return 200, {"ok": True, "web": deeplink.web_url(iid),
                     "app": deeplink.app_url(iid),
                     "intent": deeplink.android_intent(iid)}

    # ---------- POST ----------
    def post_cookie(self, query, body):
        return 200, {"ok": True, **self.service.import_cookie(
            body.get("text", ""), body.get("user_agent", ""))}

    def post_refresh(self, query, body):
        keywords = body.get("keywords")
        if isinstance(keywords, str):
            keywords = [k.strip() for k in keywords.replace("，", ",").split(",") if k.strip()]
        return 200, {"ok": True, **self.service.refresh_async(
            keywords=keywords,
            pages=body.get("pages") or None,
            dump_raw=bool(body.get("dump_raw")),
        )}

    def post_settings(self, query, body):
        return 200, {"ok": True, "config": self.service.save_settings(body.get("patch") or body)}

    def post_watch(self, query, body):
        return 200, {"ok": True, **self.service.set_watch(
            bool(body.get("enabled")), body.get("interval_seconds"))}

    def post_star(self, query, body):
        return 200, {"ok": True, **self.service.star(body.get("item_id", ""))}

    def post_hide(self, query, body):
        return 200, self.service.hide(body.get("item_id", ""))

    def post_message_check(self, query, body):
        from .message_filter import check, LABEL

        text = body.get("text", "")
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        results = []
        for ln in lines[:50]:
            r = check(ln)
            r["text"] = ln
            r["label"] = LABEL.get(r["verdict"], "")
            results.append(r)
        order = {"real": 0, "unknown": 1, "risky": 2, "spam": 3}
        results.sort(key=lambda x: order.get(x["verdict"], 9))
        return 200, {"ok": True, "results": results,
                     "summary": {k: sum(1 for r in results if r["verdict"] == k)
                                 for k in ("real", "unknown", "risky", "spam")}}

    def post_verdict(self, query, body):
        return 200, self.service.verdict(body.get("item_id", ""), body.get("verdict", ""))
