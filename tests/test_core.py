# -*- coding: utf-8 -*-
"""核心逻辑单元测试（不需要网络、不需要 Cookie）：python -m unittest discover tests"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

# 测试用临时数据目录，绝不碰真实 data/
os.environ["FISH_MSGET_DATA"] = tempfile.mkdtemp(prefix="fish-msget-test-")

from core import config as config_mod  # noqa: E402
from core import deeplink  # noqa: E402
from core.filter_rules import evaluate, local_level  # noqa: E402
from core.mtop import MtopClient, parse_cookie_string, parse_curl  # noqa: E402
from core.parse import extract_items, parse_price, parse_ts, ret_ok  # noqa: E402
from core.store import Store  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "search_page.json"


class TestSignAndCookie(unittest.TestCase):
    def test_token_split(self):
        c = MtopClient(cookie="_m_h5_tk=abcd1234efgh_1764900000000; cookie2=xyz")
        self.assertEqual(c.token(), "abcd1234efgh")

    def test_cookie_parse_and_header(self):
        d = parse_cookie_string("a=1; b=2; c")
        self.assertEqual(d, {"a": "1", "b": "2"})
        self.assertIn("a=1", MtopClient(cookie="a=1; b=2").cookie_str)

    def test_parse_curl(self):
        curl = (
            "curl 'https://h5api.m.goofish.com/h5/x/1.0/?jsv=2' "
            "-H 'cookie: _m_h5_tk=abc_1; cookie2=dead' "
            "-H 'user-agent: Mozilla/5.0 TestUA' --compressed"
        )
        got = parse_curl(curl)
        self.assertEqual(got["cookie"], "_m_h5_tk=abc_1; cookie2=dead")
        self.assertEqual(got["user_agent"], "Mozilla/5.0 TestUA")


class TestParse(unittest.TestCase):
    def test_payload_extracts_items(self):
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        ok, code = ret_ok(payload)
        self.assertTrue(ok, code)
        items = extract_items(payload)
        self.assertEqual(len(items), 3)
        first = items[0]
        self.assertEqual(first["item_id"], "789456123012")
        self.assertEqual(first["price"], 30.0)
        self.assertIn("上门喂猫", first["title"])
        self.assertEqual(first["location"], "保定")
        self.assertGreater(first["publish_ts"], 1_700_000_000)

    def test_price_and_ts_parsing(self):
        self.assertEqual(parse_price({"price": "12.5"}), 12.5)
        self.assertIsNone(parse_price("面议"))
        self.assertEqual(parse_ts("1764900000"), 1764900000)
        self.assertEqual(parse_ts("1764900000000"), 1764900000)
        self.assertIsNone(parse_ts("0"))

    def test_generic_fallback(self):
        # 结构未知时的兜底扫描
        payload = {"data": {"weird": [{"nested": {"itemId": "12345", "title": "望都 代排队 帮忙"}}]}}
        items = extract_items(payload)
        self.assertEqual(items[0]["item_id"], "12345")


class TestFilter(unittest.TestCase):
    def setUp(self):
        self.cfg = config_mod.load()

    def test_wangdu_pet_is_relevant(self):
        ev = evaluate({"title": "望都县城 上门喂猫三天 有偿", "location": "保定", "desc": ""}, self.cfg)
        self.assertIn("宠物喂养", ev["categories"])
        self.assertEqual(ev["local_level"], "county")
        self.assertTrue(ev["relevant"])
        self.assertGreaterEqual(ev["score"], 70)

    def test_other_city_excluded(self):
        ev = evaluate({"title": "广州天河 接送孩子上下学", "location": "广州", "desc": ""}, self.cfg)
        self.assertFalse(ev["relevant"])
        self.assertEqual(ev["local_level"], "none")

    def test_negative_keyword_excluded(self):
        ev = evaluate({"title": "望都 求购二手电动车 汽车保养用品", "location": "保定", "desc": ""}, self.cfg)
        self.assertFalse(ev["relevant"])
        self.assertTrue(ev["neg_hits"])

    def test_local_level_location_priority(self):
        self.assertEqual(local_level("保定", "望都 上门喂养", self.cfg), "county")
        self.assertEqual(local_level("石家庄", "望都 上门喂养", self.cfg), "county")
        self.assertEqual(local_level("", "", self.cfg), "none")


class TestStore(unittest.TestCase):
    def test_upsert_dedupe_and_query(self):
        db = Path(tempfile.mkdtemp(prefix="fish-store-")) / "t.db"
        st = Store(db)
        rec = {"item_id": "1", "title": "望都 上门喂狗", "price": 20.0, "location": "保定",
               "categories": ["宠物喂养"], "local_level": "county", "score": 80,
               "reasons": ["匹配 宠物喂养"], "url": deeplink.web_url("1"),
               "app_url": deeplink.app_url("1"), "publish_ts": int(time.time())}
        self.assertEqual(st.upsert_many([rec])["added"], 1)
        self.assertEqual(st.upsert_many([rec])["updated"], 1)
        res = st.query(category="宠物喂养")
        self.assertEqual(res["total"], 1)
        self.assertEqual(res["items"][0]["categories"], ["宠物喂养"])
        self.assertTrue(st.toggle_star("1"))
        self.assertEqual(st.query(starred=True)["total"], 1)
        csv_path = Path(tempfile.mkdtemp()) / "out.csv"
        self.assertEqual(st.export_csv(csv_path), 1)
        self.assertTrue(csv_path.read_text(encoding="utf-8-sig").startswith("item_id"))
        st.close()


class FakeClient:
    """回放固定响应，替代真网络。"""

    def __init__(self, payloads):
        self.payloads = payloads
        self.calls = []

    def search(self, keyword, page=1, rows=20, sort_field="create",
               sort_value="desc", server_city="", division=None, gps="",
               distance_m="", search_filter=""):
        self.calls.append((keyword, page))
        self.last_params = {"division": division, "gps": gps, "distance_m": distance_m}
        return self.payloads.get((keyword, page),
                                 {"ret": ["SUCCESS::调用成功"], "data": {"resultList": []}})

    @property
    def cookie_str(self):
        return ""


class TestFetcherPipeline(unittest.TestCase):
    """完整流水线：搜索响应 -> 解析 -> 筛选 -> 入库（不联网）。"""

    def setUp(self):
        self.db = Path(tempfile.mkdtemp(prefix="fish-pipe-")) / "p.db"
        self.store = Store(self.db)
        self.payload = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def tearDown(self):
        self.store.close()

    def _cfg(self):
        cfg = config_mod.load()
        cfg["search"]["keywords"] = ["上门喂养"]
        cfg["search"]["max_pages"] = 2
        cfg["search"]["interval_seconds"] = 0
        cfg["search"]["max_age_hours"] = 0      # 夹具里的时间戳是固定的，别被时效过滤掉
        cfg["search"]["region"] = {"province": "", "city": "", "area": ""}
        cfg["enrich"]["enabled"] = False        # 离线测试不补详情
        cfg["crawl"]["cookie"] = ""
        return cfg

    def test_pipeline_keeps_only_local_relevant(self):
        from core.fetcher import Fetcher

        client = FakeClient({("上门喂养", 1): self.payload})
        f = Fetcher(self._cfg(), self.store, client=client)
        steps = []
        f.on_step = steps.append
        summary = f.run(keywords=["上门喂养"], pages=2)

        # 夹具 3 条：望都喂猫(留)、广州接送(丢)、望都求购(丢)
        self.assertEqual(summary["fetched"], 3)
        self.assertEqual(summary["relevant"], 1)
        self.assertEqual(summary["added"], 1)
        self.assertEqual(summary["errors"], [])

        rows = self.store.query()
        self.assertEqual(rows["total"], 1)
        item = rows["items"][0]
        self.assertEqual(item["item_id"], "789456123012")
        self.assertEqual(item["categories"], ["宠物喂养"])
        self.assertEqual(item["local_level"], "county")
        self.assertTrue(item["url"].endswith("789456123012"))
        self.assertIn("fleamarket://item?id=", item["app_url"])
        self.assertTrue(steps, "应当有进度回调")

    def test_division_is_passed_to_search(self):
        from core.fetcher import Fetcher

        cfg = self._cfg()
        cfg["search"]["region"] = {"province": "河北", "city": "保定", "area": ""}
        cfg["search"]["gps"] = "38.7095,115.1545"
        client = FakeClient({("上门喂养", 1): self.payload})
        Fetcher(cfg, self.store, client=client).run(keywords=["上门喂养"], pages=1)
        self.assertEqual(client.last_params["division"], {"province": "河北", "city": "保定", "area": ""})
        self.assertEqual(client.last_params["gps"], "38.7095,115.1545")

    def test_pagination_stops_on_empty_page(self):
        from core.fetcher import Fetcher

        client = FakeClient({("上门喂养", 1): self.payload})
        f = Fetcher(self._cfg(), self.store, client=client)
        f.run(keywords=["上门喂养"], pages=3)
        # 第 1 页有数据，第 2 页空 -> 不再请求第 3 页
        self.assertEqual(client.calls, [("上门喂养", 1), ("上门喂养", 2)])

    def test_second_run_is_idempotent(self):
        from core.fetcher import Fetcher

        f = Fetcher(self._cfg(), self.store, client=FakeClient({("上门喂养", 1): self.payload}))
        first = f.run(keywords=["上门喂养"], pages=1)
        second = f.run(keywords=["上门喂养"], pages=1)
        self.assertEqual(first["added"], 1)
        self.assertEqual(second["added"], 0)
        self.assertEqual(second["updated"], 1)
        self.assertEqual(self.store.query()["total"], 1)


class TestFetcherCookieSafety(unittest.TestCase):
    """回归：匿名请求被风控时拿到的 x5secdata 不能被当成登录 Cookie。"""

    def test_no_cookie_means_no_cookie_writeback(self):
        from core.fetcher import Fetcher

        cfg = config_mod.load()
        cfg["crawl"]["cookie"] = ""
        cfg["search"]["keywords"] = []
        st = Store(Path(tempfile.mkdtemp()) / "f.db")
        f = Fetcher(cfg, st)
        f.client.cookies["x5secdata"] = "feng-kong"
        self.assertFalse(f._had_cookie)
        summary = f.run(keywords=[], pages=1)   # 不发请求，只验写回逻辑
        self.assertIsNone(summary.get("cookie"))
        st.close()

    def test_token_refresh_keeps_original_keys_only(self):
        from core.fetcher import Fetcher

        cfg = config_mod.load()
        cfg["crawl"]["cookie"] = "cookie2=abc; unb=42"
        cfg["search"]["keywords"] = []
        st = Store(Path(tempfile.mkdtemp()) / "f2.db")
        f = Fetcher(cfg, st)
        f.client.cookies["_m_h5_tk"] = "tok_123"
        f.client.cookies["x5secdata"] = "junk"
        summary = f.run(keywords=[], pages=1)
        self.assertIn("cookie2=abc", summary["cookie"])
        self.assertIn("_m_h5_tk=tok_123", summary["cookie"])
        self.assertNotIn("x5secdata", summary["cookie"])
        st.close()


class TestClassify(unittest.TestCase):
    """贴子性质：求助/服务/引流，以及同模板铺量折叠。"""

    def test_demand_vs_supply_vs_lead(self):
        from core.classify import classify

        demand = classify({"title": "望都县城 求帮忙接送孩子 有偿", "price": 30})
        self.assertEqual(demand["kind"], "demand")

        supply = classify({"title": "本人专业师傅 可上门 24小时 服务范围保定", "price": 50})
        self.assertEqual(supply["kind"], "supply")

        lead_price = classify({"title": "同城家具安装", "price": 0.01})
        self.assertEqual(lead_price["kind"], "lead")

        lead_word = classify({"title": "招聘兼职日结 加微信详聊", "price": 200})
        self.assertEqual(lead_word["kind"], "lead")

    def test_fold_bulk_marks_lead(self):
        from core.classify import fold_bulk

        rows = [{"item_id": str(i), "title": "【保定%s】同城家具安装服务" % c,
                 "seller": "同一个卖家", "kind": "supply"}
                for i, c in enumerate(["高碑店", "安国", "涿州"])]
        self.assertEqual(len(rows), 3)
        folded = fold_bulk(rows, min_same=3)
        self.assertEqual(folded, 3)
        self.assertTrue(all(r["kind"] == "lead" for r in rows))

    def test_fold_bulk_keeps_normal(self):
        from core.classify import fold_bulk

        rows = [{"item_id": "1", "title": "望都 上门喂猫", "seller": "a", "kind": "supply"},
                {"item_id": "2", "title": "望都 上门喂猫", "seller": "b", "kind": "supply"}]
        self.assertEqual(fold_bulk(rows, min_same=3), 0)


class TestVerdictLearning(unittest.TestCase):
    """人工一票 -> 卖家/模板降权。"""

    def _store(self):
        db = Path(tempfile.mkdtemp(prefix="fish-verdict-")) / "v.db"
        st = Store(db)
        st.upsert_many([
            {"item_id": "1", "title": "上门喂猫 本人接单", "seller": "卖家A",
             "seller_key": "卖家A", "template_key": "上门喂猫本人接单", "kind": "demand"},
            {"item_id": "2", "title": "上门喂猫 我又来了", "seller": "卖家A",
             "seller_key": "卖家A", "template_key": "上门喂猫我又来了", "kind": "demand"},
            {"item_id": "3", "title": "求人上门喂猫", "seller": "客户B",
             "seller_key": "客户B", "template_key": "求人上门喂猫", "kind": "unknown"},
        ])
        return st

    def test_peer_verdict_flags_whole_seller(self):
        st = self._store()
        st.save_verdict("1", "peer")
        self.assertEqual(st.get("1")["kind"], "supply")
        self.assertEqual(st.get("2")["kind"], "supply")      # 同一卖家一起降权
        self.assertEqual(st.get("3")["kind"], "unknown")     # 别人不受影响
        st.close()

    def test_demand_verdict_keeps(self):
        st = self._store()
        st.save_verdict("3", "demand")
        self.assertEqual(st.get("3")["kind"], "demand")
        st.close()

    def test_template_needs_two_confirmations(self):
        st = self._store()
        st.save_verdict("1", "peer")
        rules = st.verdict_rules()
        self.assertIn("卖家A", rules["sellers"])
        self.assertNotIn("上门喂猫本人接单", rules["templates"])   # 只确认 1 次，不启用模板
        st.close()


class TestDeeplink(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(deeplink.web_url("123"), "https://www.goofish.com/item?id=123")
        self.assertEqual(deeplink.app_url("123"), "fleamarket://item?id=123&flutter=true&ignoreMiddle=true")
        self.assertIn("package=com.taobao.idlefish", deeplink.android_intent("123"))


class TestBridge(unittest.TestCase):
    """APK 里走的同一条路径：JS Bridge -> Router -> Service。"""

    def setUp(self):
        from core import bridge
        self.bridge = bridge
        self.old = (config_mod.DATA_DIR, config_mod.CONFIG_PATH, config_mod.DB_PATH)
        self.dir = Path(tempfile.mkdtemp(prefix="fish-bridge-"))
        bridge.init(str(self.dir))

    def tearDown(self):
        config_mod.DATA_DIR, config_mod.CONFIG_PATH, config_mod.DB_PATH = self.old
        self.bridge.reset()

    def test_state_items_and_errors(self):
        state = json.loads(self.bridge.handle("GET", "/api/state"))
        self.assertTrue(state["ok"])
        self.assertIn("config", state)
        self.assertFalse(state["config"]["crawl"]["has_cookie"])

        saved = json.loads(self.bridge.handle(
            "POST", "/api/settings", json.dumps({"patch": {"search": {"max_pages": 2}}})))
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["config"]["search"]["max_pages"], 2)

        items = json.loads(self.bridge.handle("GET", "/api/items", "", json.dumps({"limit": "5"})))
        self.assertTrue(items["ok"])
        self.assertEqual(items["total"], 0)

        bad = json.loads(self.bridge.handle("GET", "/api/nope"))
        self.assertFalse(bad["ok"])

    def test_cookie_import_roundtrip(self):
        resp = json.loads(self.bridge.handle(
            "POST", "/api/cookie", json.dumps({"text": "_m_h5_tk=abc_1; cookie2=xyz"})))
        self.assertTrue(resp["ok"])
        state = json.loads(self.bridge.handle("GET", "/api/state"))
        self.assertTrue(state["config"]["crawl"]["has_cookie"])


class TestConfig(unittest.TestCase):
    def test_merge_keeps_unknown_keys(self):
        merged = config_mod._deep_merge({"a": {"b": 1, "c": 2}}, {"a": {"b": 9}})
        self.assertEqual(merged["a"], {"b": 9, "c": 2})

    def test_public_view_hides_cookie(self):
        view = config_mod.public_view({"crawl": {"cookie": "secret=1"}})
        self.assertNotIn("cookie", view["crawl"])
        self.assertTrue(view["crawl"]["has_cookie"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
