# -*- coding: utf-8 -*-
"""抓取调度：同城（地区筛选）搜索 → 分类预筛 → 详情补全 → 本地判定 → 入库。

闲鱼列表接口只给「省份」，要精确到保定/望都必须走详情接口（sellerDO.publishCity）。
所以流程刻意分成「便宜的第一步 + 贵的第二步」，第二步只对通过预筛的少量条目做。
"""
from __future__ import annotations

import json
import time

from . import config as config_mod
from . import deeplink
from .classify import classify as classify_kind
from .classify import fold_bulk, seller_key, template_key
from .enrich import fetch_detail
from .filter_rules import classify, evaluate, extract_district
from .mtop import MtopClient, MtopError, cookie_header, parse_cookie_string
from .parse import extract_items


class Fetcher:
    def __init__(self, cfg: dict, store, on_step=None, client=None):
        self.cfg = cfg
        self.store = store
        self.on_step = on_step or (lambda _info: None)
        crawl = cfg.get("crawl") or {}
        raw_cookie = crawl.get("cookie") or ""
        # 只有「本来就有登录态」时才把刷新后的 Cookie 写回配置：
        # 匿名请求被风控时服务端会塞 x5secdata，那不是登录态，不能当 Cookie 存下来。
        self._had_cookie = bool(raw_cookie.strip())
        self._original_keys = set(parse_cookie_string(raw_cookie).keys())
        self.client = client or MtopClient(
            cookie=raw_cookie,
            user_agent=crawl.get("user_agent") or "",
        )

    # ---------- 单条归一化 ----------
    def _decorate(self, item: dict, keyword: str, assume_local: bool = False) -> dict:
        ev = evaluate(item, self.cfg, assume_local=assume_local)
        rec = dict(item)
        rec["district"] = extract_district(item.get("location") or "",
                                           item.get("title") or "", self.cfg)
        rec.update({
            "url": deeplink.web_url(item["item_id"]),
            "app_url": deeplink.app_url(item["item_id"]),
            "categories": ev["categories"],
            "hits": [w for ws in ev["cat_hits"].values() for w in ws][:8],
            "local_level": ev["local_level"],
            "score": ev["score"],
            "reasons": ev["reasons"],
            "keyword": keyword,
            "_relevant": ev["relevant"],
        })
        return rec

    def _too_old(self, publish_ts) -> bool:
        hours = int((self.cfg.get("search") or {}).get("max_age_hours") or 0)
        if not hours or not publish_ts:
            return False
        return (time.time() - publish_ts) > hours * 3600

    # ---------- 预筛：分类 + 省份 ----------
    def _prefilter(self, item: dict, province: str, server_filtered: bool = False) -> bool:
        text = " ".join(filter(None, [item.get("title"), item.get("desc")]))
        cats, _ = classify(text, (self.cfg.get("local_filter") or {}).get("categories") or {})
        if not cats:
            return False
        loc = item.get("location") or ""
        # 服务端地区筛选已生效时，列表里是区县名（高碑店市…），不能再要求出现「河北」
        if province and not server_filtered and loc and province not in loc:
            return False
        return True

    # ---------- 主流程 ----------
    def run(self, keywords=None, pages=None, dump_raw=False) -> dict:
        search = self.cfg.get("search") or {}
        cfg_cats = (self.cfg.get("local_filter") or {}).get("categories") or {}
        if not keywords:
            keywords = list(search.get("keywords") or []) + list(search.get("demand_keywords") or [])
        keywords = [k for k in keywords if k.strip()]
        seen_kw = set()
        keywords = [k for k in keywords if not (k in seen_kw or seen_kw.add(k))]
        pages = int(pages or search.get("max_pages") or 1)
        rows = int(search.get("rows_per_page") or 20)
        interval = float(search.get("interval_seconds") or 1.5)
        sort_field = search.get("sort_field") or "create"
        sort_value = search.get("sort_value") or "desc"
        region = search.get("region") or {}
        province = (region.get("province") or "").strip()
        server_filtered = bool((region.get("province") or region.get("city")
                                or region.get("area") or "").strip())
        en = self.cfg.get("enrich") or {}

        raw_dir = config_mod.DATA_DIR / "raw"
        if dump_raw:
            raw_dir.mkdir(parents=True, exist_ok=True)

        summary = {"fetched": 0, "relevant": 0, "added": 0, "updated": 0,
                   "keywords": {}, "errors": [], "pages": pages, "enriched": 0}

        candidates: dict[str, dict] = {}
        total_steps = max(1, len(keywords) * pages)
        step = 0

        for kw in keywords:
            kw_stat = {"fetched": 0, "relevant": 0, "pages_ok": 0}
            for page in range(1, pages + 1):
                step += 1
                self.on_step({"phase": "抓取", "keyword": kw, "page": page, "pages": pages,
                              "done": step - 1, "total": total_steps})
                try:
                    payload = self.client.search(
                        kw, page=page, rows=rows,
                        sort_field=sort_field, sort_value=sort_value,
                        division=region or None,
                        gps=search.get("gps") or "",
                        distance_m=search.get("distance_m") or "",
                    )
                except MtopError as exc:
                    summary["errors"].append("%s 第%d页：%s｜%s" % (kw, page, exc, exc.hint))
                    break
                if dump_raw:
                    stamp = time.strftime("%Y%m%d-%H%M%S")
                    safe_kw = "".join(ch for ch in kw if ch.isalnum() or ch in "_-") or "kw"
                    (raw_dir / ("%s-%s-p%d.json" % (stamp, safe_kw, page))).write_text(
                        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
                items = extract_items(payload)
                if not items:
                    break
                for it in items:
                    kw_stat["fetched"] += 1
                    it["keyword"] = kw
                    if not self._prefilter(it, province, server_filtered):
                        continue
                    candidates.setdefault(it["item_id"], it)
                if interval:
                    time.sleep(interval)
            summary["keywords"][kw] = kw_stat
            summary["fetched"] += kw_stat["fetched"]

        # ---------- 详情补全（只为通过预筛的少量条目） ----------
        if en.get("enabled", True) and candidates:
            known = self.store.known() if hasattr(self.store, "known") else {}
            # 已经入库且已拿到发布时间的，不再重复请求详情（省请求 = 少触发风控）
            todo = [it for it in candidates.values()
                    if not (known.get(it["item_id"]) and it.get("publish_ts"))]
            todo = todo[: int(en.get("max_items") or 40)]
            gap = float(en.get("interval_seconds") or 1.2)
            for i, it in enumerate(todo):
                self.on_step({"phase": "补全", "keyword": it.get("keyword", ""), "page": 0,
                              "done": i, "total": len(todo)})
                detail = fetch_detail(self.client, it["item_id"])
                if detail:
                    summary["enriched"] += 1
                    city = detail.get("publish_city") or ""
                    if city:
                        it["location"] = ("%s %s" % (province, city)).strip() if province else city
                    if not it.get("publish_ts") and detail.get("publish_ts"):
                        it["publish_ts"] = detail["publish_ts"]
                    if it.get("price") is None and detail.get("price") is not None:
                        it["price"] = detail["price"]
                if gap:
                    time.sleep(gap)

        # ---------- 本地判定 + 入库 ----------
        records = []
        require_city = bool(en.get("require_city_match", True))
        city_alias = [c for c in ((self.cfg.get("local_filter") or {}).get("city_aliases") or []) if c]
        county_alias = [c for c in ((self.cfg.get("local_filter") or {}).get("county_aliases") or []) if c]

        for it in candidates.values():
            sel = " ".join(filter(None, [it.get("title"), it.get("desc")]))
            cats, _ = classify(sel, cfg_cats)
            if not cats:
                continue
            loc = it.get("location") or ""
            if require_city and city_alias and not server_filtered:
                hit_city = any(c in loc for c in city_alias) or any(c in sel for c in county_alias + city_alias)
                if not hit_city:
                    continue
            if self._too_old(it.get("publish_ts")):
                continue
            rec = self._decorate(it, it.get("keyword") or "", assume_local=server_filtered)
            if not rec["_relevant"]:
                continue
            info = classify_kind(rec)
            rec["kind"] = info["kind"]
            rec["kind_reasons"] = info["reasons"]
            rec["seller_key"] = seller_key(rec)
            rec["template_key"] = template_key(rec)
            records.append(rec)

        # 人工判定学到的规则（"这是同行"点过的卖家/标题模板）
        try:
            rules = self.store.verdict_rules()
        except Exception:
            rules = {"sellers": set(), "templates": set(),
                     "demand_sellers": set(), "hide_sellers": set()}
        for rec in records:
            sk, tk = rec.get("seller_key") or "", rec.get("template_key") or ""
            if sk in rules["sellers"] or tk in rules["templates"]:
                rec["kind"] = "supply"
                rec.setdefault("kind_reasons", []).append("人工标记（同行）")
            elif sk in rules["demand_sellers"]:
                rec["kind"] = "demand"
                rec.setdefault("kind_reasons", []).append("人工标记（客户求助）")

        folded = fold_bulk(records)
        self.on_step({"phase": "入库", "done": total_steps, "total": total_steps})
        result = self.store.upsert_many(records)
        summary.update(result)
        summary["relevant"] = len(records)
        summary["leads"] = sum(1 for r in records if r.get("kind") == "lead")
        summary["folded"] = folded
        for kw, st in summary["keywords"].items():
            self.store.add_run(kw, pages, st["fetched"], 0,
                               "; ".join(summary["errors"])[:500] if summary["errors"] else "")
        if self._had_cookie:
            keep = {
                k: v for k, v in self.client.cookies.items()
                if k in self._original_keys or k in ("_m_h5_tk", "_m_h5_tk_enc")
            }
            summary["cookie"] = cookie_header(keep)
        return summary
