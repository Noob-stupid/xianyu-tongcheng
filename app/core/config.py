# -*- coding: utf-8 -*-
"""配置读写：单文件 JSON，缺省值深合并，敏感项（Cookie）只留在本地 data/ 下。"""
from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
ROOT = APP_DIR.parent
DATA_DIR = Path(os.environ.get("FISH_MSGET_DATA") or (ROOT / "data"))
CONFIG_PATH = DATA_DIR / "config.json"
DB_PATH = DATA_DIR / "fish.db"

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

DEFAULT_CONFIG = {
    "app": {"version": "0.1.0"},
    "search": {
        # 服务名：能稳定抓到「谁在接这类单」（同行/服务方为主）
        "keywords": [
            "上门喂养",
            "代接送",
            "接送孩子",
            "汽车保养",
            "汽车检测",
            "跑腿代办",
            "代排队",
        ],
        # 求助语式：客户发帖更像这么写，命中率低但一旦出现就是真需求
        "demand_keywords": [
            "求帮忙",
            "求代取",
            "求喂养",
            "找人接送",
            "求跑腿",
            "求助代办",
        ],
        "rows_per_page": 20,
        "max_pages": 1,
        "interval_seconds": 2.0,
        "sort_field": "create",
        "sort_value": "desc",
        # 空字符串 = 不向服务端下发城市过滤（本地按所在地/正文判定，稳）
        # 填 "保定" 则额外带 propValueStr={"city": "保定"}，属于实验开关
        "server_city": "",
        "max_age_hours": 96,
        # 闲鱼网页端「地区」筛选：province/city/area 用平台里的名字（河北 / 保定 / 望都县）
        # 只在网页 filter 面板里生效，等价于「同城」；area 留空则只按市筛
        "region": {"province": "河北", "city": "保定", "area": ""},
        # 「搜索范围」距离筛选（米）。0/空 = 不限；填 50000 就是 50km 内
        "distance_m": "",
        # 定位（纬度,经度）——望都县城；填了才做「附近」筛选
        "gps": "38.7095,115.1545",
    },
    "enrich": {
        "enabled": True,
        "max_items": 12,
        "interval_seconds": 2.0,
        "require_city_match": True,
    },
    "watch": {"interval_seconds": 180},
    "crawl": {
        "cookie": "",
        "user_agent": DEFAULT_UA,
        "cookie_domain": ".goofish.com",
    },
    "local_filter": {
        "county_aliases": ["望都", "望都县"],
        "city_aliases": ["保定"],
        # 保定的区县（从闲鱼地区接口抄的官方名），用来区分「保定哪里」
        "districts": [
            "望都县", "竞秀区", "莲池区", "满城区", "清苑区", "徐水区", "涞水县", "阜平县",
            "定兴县", "唐县", "高阳县", "容城县", "涞源县", "安新县", "易县", "曲阳县",
            "蠡县", "顺平县", "博野县", "雄县", "涿州市", "定州市", "安国市", "高碑店市",
        ],
        "require_local": True,
        "allow_city_level": True,
        "categories": {
            "宠物喂养": ["上门喂养", "喂猫", "喂狗", "遛狗", "铲屎", "寄养", "看猫", "看狗", "宠物"],
            "接送孩子": ["接送孩子", "代接送", "接娃", "送娃", "带娃", "上下学", "校车", "幼儿园", "小学接送"],
            "汽车保养": ["保养", "换机油", "洗车", "补胎", "打蜡", "贴膜", "四轮定位", "轮胎"],
            "汽车检测": ["检车", "验车", "年检", "年审", "审车", "上牌", "过户", "车检"],
            "跑腿代办": ["代办", "跑腿", "代买", "代取", "代排队", "代缴", "代跑", "帮我", "帮忙"],
            "家政维修": ["维修", "疏通", "搬家", "保洁", "开锁", "换锁", "修水管", "修门"],
        },
        "ask_words": ["求助", "有偿", "帮忙", "求", "寻", "急", "需要", "能不能", "谁", "代"],
        "negative": ["求购", "收购", "招聘", "兼职", "学徒", "批发",
                     # 卖车/卖货的噪声，别把「刚做完大保养」当成保养服务
                     "原版原漆", "实表", "车况", "自用出", "转卖", "首付", "分期",
                     "包邮", "全新未拆", "科目一", "科目二"],
    },
    "ui": {"default_hours": 96, "page_size": 30},
}


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    raw = {}
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
    return _deep_merge(DEFAULT_CONFIG, raw if isinstance(raw, dict) else {})


def save(cfg: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(cfg, ensure_ascii=False, indent=2)
    fd, tmp = tempfile.mkstemp(dir=str(DATA_DIR), prefix=".config-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(payload)
    os.replace(tmp, CONFIG_PATH)


def update(patch: dict) -> dict:
    cfg = _deep_merge(load(), patch)
    save(cfg)
    return cfg


def public_view(cfg: dict) -> dict:
    """给界面看的配置：Cookie 只回是否已配置与长度，不回原文。"""
    view = copy.deepcopy(cfg)
    cookie = (view.get("crawl") or {}).pop("cookie", "") or ""
    view["crawl"]["has_cookie"] = bool(cookie.strip())
    view["crawl"]["cookie_length"] = len(cookie.strip())
    return view
