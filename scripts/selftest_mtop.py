# -*- coding: utf-8 -*-
r"""真实网络自检：验证 mtop 签名链路、抓取可用性，并输出「字段覆盖报告」。

用法：
    python scripts\selftest_mtop.py            # 用配置里的 Cookie 抓「上门喂养」第 1 页
    python scripts\selftest_mtop.py 汽车检测 2  # 指定关键词与页数
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

from core import config as config_mod  # noqa: E402
from core.mtop import MtopClient, MtopError  # noqa: E402
from core.parse import extract_items, extract_total, ret_ok  # noqa: E402


def mask(cookie: str) -> str:
    if not cookie:
        return "（空）"
    return cookie[:24] + "…（共 " + str(len(cookie)) + " 字符）"


def coverage(items) -> str:
    n = len(items)
    if not n:
        return "  无条目"
    fields = {
        "title": lambda x: bool(x.get("title")),
        "price": lambda x: x.get("price") is not None,
        "pic": lambda x: bool(x.get("pic")),
        "seller": lambda x: bool(x.get("seller")),
        "location": lambda x: bool(x.get("location")),
        "publish_ts": lambda x: bool(x.get("publish_ts")),
    }
    lines = []
    for name, fn in fields.items():
        c = sum(1 for x in items if fn(x))
        lines.append("  %-10s %3d/%3d" % (name, c, n))
    return "\n".join(lines)


def main() -> int:
    kw = sys.argv[1] if len(sys.argv) > 1 else "上门喂养"
    pages = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    cfg = config_mod.load()
    cookie = (cfg.get("crawl") or {}).get("cookie") or ""
    print("数据目录：", config_mod.DATA_DIR)
    print("Cookie：", mask(cookie))
    if not cookie:
        print("⚠ 还没配置 Cookie，这次请求一定会被风控拦（RGV587）。")
        print("  先跑 登录并导入Cookie.bat，或在程序设置里粘贴「复制为 cURL」。")

    client = MtopClient(cookie=cookie, user_agent=(cfg.get("crawl") or {}).get("user_agent") or "")
    print("初始 _m_h5_tk：", client.token() or "（无，首次请求会向服务端换一个）")

    all_items = []
    for page in range(1, pages + 1):
        t0 = time.time()
        try:
            payload = client.search(kw, page=page, rows=20,
                                    sort_field=cfg["search"]["sort_field"],
                                    sort_value=cfg["search"]["sort_value"])
        except MtopError as exc:
            print("\n✗ 请求失败：" + str(exc))
            print("  code:", exc.code)
            if exc.hint:
                print("  提示:", exc.hint)
            print("  当前 _m_h5_tk：", client.token() or "（没拿到）")
            print("  已获得 Cookie 数：", len(client.cookies))
            return 1
        ok, code = ret_ok(payload)
        items = extract_items(payload)
        total = extract_total(payload)
        dt = time.time() - t0
        print("\n✓ 第 %d 页：ret=%s ok=%s 耗时=%.1fs 条目=%d 服务端total=%s"
              % (page, code, ok, dt, len(items), total))
        all_items += items

    print("\n字段覆盖报告（3 个未验证问题里的 2 个，看这里就够）：")
    print(coverage(all_items))
    print("\n前 3 条样本：")
    for it in all_items[:3]:
        print("  ·", json.dumps({k: it.get(k) for k in
                                 ("item_id", "title", "price", "location", "publish_ts")},
                                ensure_ascii=False))

    raw_dir = config_mod.DATA_DIR / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    tail = raw_dir / ("selftest-" + time.strftime("%Y%m%d-%H%M%S") + ".json")
    tail.write_text(json.dumps({"keyword": kw, "cookies": client.cookie_str},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n原始留档目录：", raw_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
