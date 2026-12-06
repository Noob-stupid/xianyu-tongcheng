# -*- coding: utf-8 -*-
"""本地筛选与打标：地区（望都/保定）+ 代办求助分类 + 噪声排除 + 打分。"""
from __future__ import annotations

import re

LOCAL_COUNTY = "county"

# 保定行政区（闲鱼地区接口里的官方名字，顺序无关）
DEFAULT_DISTRICTS = (
    "望都县", "竞秀区", "莲池区", "满城区", "清苑区", "徐水区", "涞水县", "阜平县",
    "定兴县", "唐县", "高阳县", "容城县", "涞源县", "安新县", "易县", "曲阳县",
    "蠡县", "顺平县", "博野县", "雄县", "涿州市", "定州市", "安国市", "高碑店市",
)
_DISTRICT_RE = re.compile(r"([一-龥]{2,4}(?:区|县|市))")


def extract_district(location: str, title: str = "", cfg: dict | None = None) -> str:
    """从「所在地/标题」里认出保定哪个区县，用于区分「保定哪里」。"""
    names = ((cfg or {}).get("local_filter") or {}).get("districts") or DEFAULT_DISTRICTS
    pool = set(names)
    for src in (location or "", title or ""):
        for m in _DISTRICT_RE.finditer(src):
            if m.group(1) in pool:
                return m.group(1)
    return ""
LOCAL_CITY = "city"
LOCAL_NONE = "none"


def _hit_words(text: str, words) -> list[str]:
    text = text or ""
    hits = []
    for w in words or []:
        if w and w in text:
            hits.append(w)
    return hits


def classify(text: str, categories: dict) -> tuple[list[str], dict]:
    """返回命中的分类与每类命中的词。"""
    got, detail = [], {}
    for cat, words in (categories or {}).items():
        hits = _hit_words(text, words)
        if hits:
            got.append(cat)
            detail[cat] = hits
    return got, detail


def local_level(location: str, text: str, cfg: dict) -> str:
    """县域证据优先于城市证据：所在地或正文出现「望都」就算县域。"""
    lf = cfg.get("local_filter") or {}
    counties = lf.get("county_aliases") or ["望都"]
    cities = lf.get("city_aliases") or ["保定"]
    loc = location or ""
    if _hit_words(loc, counties) or _hit_words(text, counties):
        return LOCAL_COUNTY
    if _hit_words(loc, cities) or _hit_words(text, cities):
        return LOCAL_CITY
    return LOCAL_NONE


def evaluate(item: dict, cfg: dict, assume_local: bool = False) -> dict:
    lf = cfg.get("local_filter") or {}
    text = " ".join(filter(None, [item.get("title"), item.get("desc"), item.get("location")]))
    cats, cat_hits = classify(text, lf.get("categories") or {})
    ask_hits = _hit_words(text, lf.get("ask_words") or [])
    neg_hits = _hit_words(text, lf.get("negative") or [])
    level = local_level(item.get("location", ""), text, cfg)
    # 服务端已经用「地区筛选」限定了范围时，列表里只剩区县名（高碑店市/望都县…），
    # 没有「保定」两个字，所以这里按「本地」处理，别把真帖全丢掉。
    if level == LOCAL_NONE and assume_local:
        level = LOCAL_CITY

    reasons = []
    if cats:
        reasons.append("匹配 " + "、".join(cats))
    if ask_hits:
        reasons.append("求助词 " + "、".join(ask_hits[:4]))
    if level == LOCAL_COUNTY:
        reasons.append("望都")
    elif level == LOCAL_CITY:
        reasons.append("保定")
    if neg_hits:
        reasons.append("噪声 " + "、".join(neg_hits[:3]))

    # 相关度：分类是硬门槛，地区决定强弱
    score = 0
    if cats:
        score += 45 + 10 * min(len(cats), 3)
    if level == LOCAL_COUNTY:
        score += 30
    elif level == LOCAL_CITY:
        score += 12
    if ask_hits:
        score += min(15, 4 * len(ask_hits))
    if neg_hits:
        score -= 35
    score = max(0, min(100, score))

    require_local = bool(lf.get("require_local", True))
    allow_city = bool(lf.get("allow_city_level", True))
    local_ok = level == LOCAL_COUNTY or (allow_city and level == LOCAL_CITY)
    relevant = bool(cats) and (local_ok or not require_local) and not neg_hits

    return {
        "relevant": relevant,
        "categories": cats,
        "cat_hits": cat_hits,
        "ask_hits": ask_hits,
        "neg_hits": neg_hits,
        "local_level": level,
        "score": score,
        "reasons": reasons,
    }

