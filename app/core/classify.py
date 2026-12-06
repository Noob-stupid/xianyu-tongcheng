# -*- coding: utf-8 -*-
"""帖子性质判定：需求（求助/代办） / 服务（上门接单） / 钓鱼引流。

客户要的是「能马上接的活」和「干净的信息」，所以这里做三件事：
1. 把「求助方发帖」和「服务方接单」分开，需求优先
2. 打出明显的钓鱼/引流特征（1 元引流、加微信、刷单招聘、批量铺量）
3. 同一卖家一次铺几十条同模板帖，直接折叠成引流
"""
from __future__ import annotations

import re

KIND_DEMAND = "demand"
KIND_SUPPLY = "supply"
KIND_LEAD = "lead"
KIND_UNKNOWN = "unknown"

# 求助是「语式」而不是几个字：单看「代」「帮」「求」都会被服务方的话术命中
# （「代取代送」「帮您跑腿」「求好评」），所以这里用标题形态判断。
DEMAND_PATTERNS = (
    r"^求", r"求助", r"求(帮|代|带|人|推荐|购|租|借|问|找)",
    r"有没有人", r"谁(能|有|帮|在)", r"找(个|人|一位)", r"急(找|求|需|人)",
    r"需要人(帮|接|送)?", r"有偿求", r"^寻", r"求帮忙", r"拜托",
)
_DEMAND_RE = re.compile("|".join(DEMAND_PATTERNS))

# 同行特征：出现任意一条基本就是「我在接单」，不是来找人办事的
SUPPLY_STRONG = (
    "本人", "接单", "承接", "专业师傅", "可上门", "24小时", "24h", "为您服务",
    "价格详谈", "包月", "本公司", "主做", "有需要联系", "随时联系", "我帮您",
    "找我", "师傅上门", "可代", "可接", "全天",
)
SUPPLY_WORDS = (
    "我们", "专业", "师傅", "服务范围", "团队", "多年经验", "自主预约",
    "随时", "上门服务", "收费", "价格", "一次", "长期", "起步",
)
LEAD_WORDS = (
    "加微信", "加v", "加V", "私聊", "私信", "刷单", "日结", "招代理", "招人",
    "兼职", "招聘", "贷款", "办证", "代开", "发票", "点赞", "注册", "下载app",
    "引流", "点开", "看我主页", "转发", "助力", "助力砍价", "佣金", "返现",
    "免费领", "0元", "一元", "1元起",
)

# 价格低到不真实，基本是挂 1 元引流的
LEAD_PRICE_MAX = 1.01
_TEMPLATE_STRIP = re.compile(r"[\s【】\[\]（）()｜|·、,，.。!！?？:：\-—~～/\\]+")


def seller_key(it: dict) -> str:
    return (it.get("seller") or "").strip() or ("id:" + str(it.get("item_id") or ""))


def template_key(it: dict) -> str:
    """标题模板：去掉地名括号、标点与数字，取前 12 字。"""
    title = _TEMPLATE_STRIP.sub("", it.get("title") or "")
    title = re.sub(r"\d+", "", title)
    return title[:12]


def _hits(text: str, words) -> list:
    return [w for w in words if w and w in text]


def classify(item: dict, cfg: dict | None = None) -> dict:
    title = item.get("title") or ""
    text = " ".join(filter(None, [title, item.get("desc")]))
    price = item.get("price")
    demand = [m.group(0) for m in _DEMAND_RE.finditer(title)] or              [m.group(0) for m in _DEMAND_RE.finditer(text[:60])]
    supply = _hits(text, SUPPLY_STRONG) + _hits(text, SUPPLY_WORDS)
    lead = _hits(text, LEAD_WORDS)

    level = KIND_UNKNOWN
    reasons = []
    if lead:
        level = KIND_LEAD
        reasons.append("钓鱼词:" + "、".join(lead[:3]))
    if price is not None and price <= LEAD_PRICE_MAX:
        level = KIND_LEAD
        reasons.append("诱饵价 %s" % price)
    if level != KIND_LEAD:
        strong = _hits(text, SUPPLY_STRONG)
        # 判断顺序：先看是不是同行在接单（有强特征就基本不是求助）
        if demand and not strong and len(supply) <= 1:
            level = KIND_DEMAND
            reasons.append("求助语式:" + "、".join(demand[:3]))
        elif strong:
            level = KIND_SUPPLY
            reasons.append("同行特征:" + "、".join(strong[:3]))
        elif demand:
            # 既是求助语式又带服务话术：标题以「求」开头的仍按求助算
            if title.strip().startswith(("求", "寻", "有没有", "谁", "找")):
                level = KIND_DEMAND
                reasons.append("标题是求助口吻")
            else:
                level = KIND_SUPPLY
                reasons.append("更像接单口吻")
        elif supply:
            level = KIND_SUPPLY
            reasons.append("服务词:" + "、".join(supply[:3]))
        else:
            level = KIND_UNKNOWN
    return {"kind": level, "reasons": reasons,
            "demand_hits": demand, "supply_hits": supply, "lead_hits": lead}


_BRACKET = re.compile(r"[【\[（(][^】\]）)]*[】\]）)]")


def _bigrams(text: str) -> set:
    # 铺量帖常把地名塞在【】里，先去掉括号段再比，才看得出是同一个模板
    text = _BRACKET.sub("", text or "")
    text = _TEMPLATE_STRIP.sub("", text)
    return {text[i:i + 2] for i in range(len(text) - 1)} if len(text) > 1 else {text}


def similar(a: str, b: str, threshold: float = 0.55) -> bool:
    """标题相似度（字符二元组 Jaccard），用来识别「换个地名重发一遍」的铺量帖。"""
    sa, sb = _bigrams(a), _bigrams(b)
    if not sa or not sb:
        return False
    inter = len(sa & sb)
    jaccard = inter / len(sa | sb)
    contain = inter / min(len(sa), len(sb))   # 一条是另一条的「加前缀/换地名」版
    return max(jaccard, contain * 0.9) >= threshold


def fold_bulk(records: list, min_same: int = 3, threshold: float = 0.55) -> int:
    """同一卖家在本次结果里铺了 ≥min_same 条相似标题 → 判为批量引流，原地改 kind。"""
    by_seller: dict[str, list] = {}
    for r in records:
        by_seller.setdefault(seller_key(r), []).append(r)

    folded = 0
    for _seller, rows in by_seller.items():
        if len(rows) < min_same:
            continue
        clusters: list[list] = []
        for r in rows:
            placed = False
            for cluster in clusters:
                if similar(r.get("title") or "", cluster[0].get("title") or "", threshold):
                    cluster.append(r)
                    placed = True
                    break
            if not placed:
                clusters.append([r])
        for cluster in clusters:
            if len(cluster) >= min_same:
                for r in cluster:
                    r["kind"] = KIND_LEAD
                    reasons = r.setdefault("kind_reasons", [])
                    reasons.append("同卖家铺量 %d 条相似帖" % len(cluster))
                    folded += 1
    return folded


KIND_LABEL = {
    KIND_DEMAND: "客户求助",
    KIND_SUPPLY: "同行接单",
    KIND_LEAD: "引流/钓鱼",
    KIND_UNKNOWN: "未分类",
}
