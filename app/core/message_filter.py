# -*- coding: utf-8 -*-
"""私信/留言筛子：客户发了服务帖后，会收到一堆擦边、传单、骗子消息。

目标不是「全自动回复」，而是先替客户把垃圾挡在外面，只把「像真客户」的拎出来。
判定分四档：
  real    像真客户（有具体事项 + 时间/地点）
  risky   有交易风险（要求加微信、转账、点链接、先交定金）
  spam    擦边 / 传单 / 招聘 / 贷款 / 刷单
  unknown 看不出，人工看一眼
"""
from __future__ import annotations

import re

REAL_WORDS = (
    "我家", "孩子", "猫咪", "狗狗", "喂猫", "喂狗", "遛狗", "接送", "保养", "检车",
    "代取", "代买", "代排队", "取快递", "拿药", "排队", "上门", "多少钱", "怎么收费",
    "什么价", "有空吗", "能来吗", "明天", "今天", "后天", "周末", "下午", "上午",
    "晚上", "地址", "小区", "几点", "多久", "急",
    # 口语求助常见说法，没有具体时间地点也算真需求
    "放学", "没人接", "帮忙接", "接一下", "能来吗", "能来", "来一趟", "有空",
    "帮个忙", "麻烦你", "问一下", "怎么收", "多少钱一次",
)
SPAM_WORDS = (
    # 擦边
    "约", "包夜", "陪玩", "陪聊", "美女", "帅哥", "交友", "脱单", "同城约", "上门服务小姐姐",
    "按摩", "足疗", "spa", "裸聊", "视频聊", "看照片",
    # 传单/电销
    "贷款", "信用卡", "办证", "发票", "刷单", "日结", "兼职", "招聘", "招人", "招代理",
    "加盟", "代理", "扫码", "下载app", "优惠券", "返利", "免费领", "领红包", "0元",
    # 强营销
    "加微信", "加v", "加V", "私聊", "看我主页", "点开", "长按识别",
)
RISKY_WORDS = (
    "转账", "微信支付", "支付宝转账", "先交定金", "定金", "押金", "保证金", "走线下",
    "别走平台", "点链接", "http", "二维码", "扫码付", "先付", "红包", "银行卡",
)

_SPAM_RE = re.compile("|".join(re.escape(w) for w in SPAM_WORDS if len(w) >= 2), re.I)
_RISKY_RE = re.compile("|".join(re.escape(w) for w in RISKY_WORDS), re.I)
_CONCRETE_RE = re.compile(r"(\d+\s*(点|号|楼|单元|公里|km|小时|天|元|块))|(\d{1,2}[:：]\d{2})")


def check(text: str) -> dict:
    text = (text or "").strip()
    if not text:
        return {"verdict": "unknown", "score": 0, "reasons": ["空消息"], "real_hits": [],
                "spam_hits": [], "risky_hits": []}

    spam = sorted({m.group(0) for m in _SPAM_RE.finditer(text)})
    risky = sorted({m.group(0) for m in _RISKY_RE.finditer(text)})
    real = [w for w in REAL_WORDS if w in text]
    concrete = bool(_CONCRETE_RE.search(text))

    score = 0
    score += len(real) * 12 + (20 if concrete else 0)
    score -= len(spam) * 30
    score -= len(risky) * 15
    if len(text) < 6:
        score -= 10
    score = max(-100, min(100, score))

    reasons = []
    if spam:
        reasons.append("命中垃圾词：" + "、".join(spam[:5]))
    if risky:
        reasons.append("有交易风险词：" + "、".join(risky[:5]))
    if real:
        reasons.append("像真需求：" + "、".join(real[:5]))
    if concrete:
        reasons.append("带具体时间/地址/数量")

    if spam and not real:
        verdict = "spam"
    elif risky:
        verdict = "risky"
    elif len(real) >= 2 or (real and concrete):
        verdict = "real"
    elif real:
        verdict = "unknown"
    else:
        verdict = "spam" if score < -20 else "unknown"

    return {"verdict": verdict, "score": score, "reasons": reasons,
            "real_hits": real, "spam_hits": spam, "risky_hits": risky}


LABEL = {"real": "真客户", "risky": "有风险", "spam": "垃圾/擦边", "unknown": "待人工看"}
