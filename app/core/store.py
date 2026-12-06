# -*- coding: utf-8 -*-
"""SQLite 存储：增量去重（按 item_id upsert）、搜索、收藏、统计、导出。"""
from __future__ import annotations

import csv
import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    item_id       TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    price         REAL,
    pic           TEXT,
    seller        TEXT,
    location      TEXT,
    publish_ts    INTEGER,
    first_seen_ts INTEGER NOT NULL,
    last_seen_ts  INTEGER NOT NULL,
    url           TEXT,
    app_url       TEXT,
    categories    TEXT,
    hits          TEXT,
    local_level   TEXT,
    score         INTEGER DEFAULT 0,
    reasons       TEXT,
    keyword       TEXT,
    desc          TEXT,
    starred       INTEGER DEFAULT 0,
    hidden        INTEGER DEFAULT 0,
    kind          TEXT,
    kind_reasons  TEXT,
    district      TEXT,
    seller_key    TEXT,
    template_key  TEXT
);
CREATE TABLE IF NOT EXISTS verdicts (
    item_id      TEXT PRIMARY KEY,
    verdict      TEXT NOT NULL,
    seller_key   TEXT,
    template_key TEXT,
    ts           INTEGER
);
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_ts  INTEGER,
    finished_ts INTEGER,
    keyword     TEXT,
    pages       INTEGER,
    fetched     INTEGER,
    added       INTEGER,
    error       TEXT
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_items_seen ON items(first_seen_ts DESC);
CREATE INDEX IF NOT EXISTS idx_items_pub ON items(publish_ts DESC);
CREATE INDEX IF NOT EXISTS idx_items_kind ON items(kind);
"""

MIGRATIONS = (
    ("district", "TEXT"),
    ("kind", "TEXT"),
    ("kind_reasons", "TEXT"),
    ("seller_key", "TEXT"),
    ("template_key", "TEXT"),
)

INSERT_SQL = (
    "INSERT INTO items (item_id, title, price, pic, seller, location, publish_ts,"
    " first_seen_ts, last_seen_ts, url, app_url, categories, hits, local_level, score,"
    " reasons, keyword, desc, kind, kind_reasons, seller_key, template_key, district)"
    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
)
UPDATE_SQL = (
    "UPDATE items SET title=?, price=?, pic=?, seller=?, location=?, publish_ts=?,"
    " last_seen_ts=?, url=?, app_url=?, categories=?, hits=?, local_level=?, score=?,"
    " reasons=?, keyword=?, desc=?, kind=?, kind_reasons=?, seller_key=?, template_key=?,"
    " district=? WHERE item_id=?"
)


def _now() -> int:
    return int(time.time())


def _jlist(value) -> str:
    return json.dumps(value or [], ensure_ascii=False)


class Store:
    def __init__(self, db_path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.executescript(INDEXES)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.commit()

    def _migrate(self) -> None:
        cols = {row["name"] for row in self.conn.execute("PRAGMA table_info(items)")}
        for name, ddl in MIGRATIONS:
            if name not in cols:
                self.conn.execute("ALTER TABLE items ADD COLUMN %s %s" % (name, ddl))
        self.conn.commit()

    # ---------- 写入 ----------
    def upsert_many(self, records) -> dict:
        added = updated = 0
        now = _now()
        cur = self.conn.cursor()
        for r in records:
            iid = str(r.get("item_id") or "").strip()
            if not iid:
                continue
            head = (
                (r.get("title") or "")[:200],
                r.get("price"),
                r.get("pic") or "",
                r.get("seller") or "",
                r.get("location") or "",
                r.get("publish_ts"),
                now,
                r.get("url") or "",
                r.get("app_url") or "",
                _jlist(r.get("categories")),
                _jlist(r.get("hits")),
                r.get("local_level") or "none",
                int(r.get("score") or 0),
                _jlist(r.get("reasons")),
                r.get("keyword") or "",
                (r.get("desc") or "")[:600],
                r.get("kind") or "",
                _jlist(r.get("kind_reasons")),
                r.get("seller_key") or "",
                r.get("template_key") or "",
                r.get("district") or "",
            )
            exists = cur.execute("SELECT 1 FROM items WHERE item_id=?", (iid,)).fetchone()
            if exists:
                cur.execute(UPDATE_SQL, head + (iid,))
                updated += 1
            else:
                cur.execute(INSERT_SQL, (iid,) + head[:6] + (now,) + head[6:])
                added += 1
        self.conn.commit()
        return {"added": added, "updated": updated}

    def add_run(self, keyword: str, pages: int, fetched: int, added: int, error: str = "") -> None:
        now = _now()
        self.conn.execute(
            "INSERT INTO runs (started_ts, finished_ts, keyword, pages, fetched, added, error)"
            " VALUES (?,?,?,?,?,?,?)",
            (now, now, keyword, pages, fetched, added, error),
        )
        self.conn.commit()

    def toggle_star(self, item_id: str) -> int:
        row = self.conn.execute("SELECT starred FROM items WHERE item_id=?", (item_id,)).fetchone()
        if not row:
            return 0
        val = 0 if row["starred"] else 1
        self.conn.execute("UPDATE items SET starred=? WHERE item_id=?", (val, item_id))
        self.conn.commit()
        return val

    # ---------- 人工判定 ----------
    def save_verdict(self, item_id: str, verdict: str) -> dict:
        """verdict: peer（同行）/ demand（客户求助）/ hide（不相关）。"""
        row = self.conn.execute(
            "SELECT seller_key, template_key FROM items WHERE item_id=?", (item_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "找不到这条"}
        self.conn.execute(
            "INSERT OR REPLACE INTO verdicts (item_id, verdict, seller_key, template_key, ts)"
            " VALUES (?,?,?,?,?)",
            (item_id, verdict, row["seller_key"] or "", row["template_key"] or "", _now()))
        self.conn.commit()
        self.apply_verdicts()
        return {"ok": True, "item_id": item_id, "verdict": verdict,
                "seller_key": row["seller_key"] or ""}

    def verdict_rules(self) -> dict:
        rows = self.conn.execute(
            "SELECT verdict, seller_key, template_key FROM verdicts").fetchall()
        peers, demands, hides = set(), set(), set()
        tpl_count: dict[str, int] = {}
        tpl_peer: dict[str, int] = {}
        for r in rows:
            v, sk, tk = r["verdict"], r["seller_key"] or "", r["template_key"] or ""
            if v == "peer":
                if sk:
                    peers.add(sk)
                if tk:
                    tpl_count[tk] = tpl_count.get(tk, 0) + 1
                    tpl_peer[tk] = tpl_peer.get(tk, 0) + 1
            elif v == "demand":
                if sk:
                    demands.add(sk)
            elif v == "hide":
                if sk:
                    hides.add(sk)
        # 模板要 ≥2 次人工确认才生效，避免一次误点把同类真求助也压掉
        tpls = {tk for tk, n in tpl_peer.items() if n >= 2}
        return {"sellers": peers, "templates": tpls,
                "demand_sellers": demands, "hide_sellers": hides}

    def apply_verdicts(self) -> dict:
        """把人工判定的学习结果落到库里的 kind / hidden 上。"""
        rules = self.verdict_rules()
        changed = 0
        for row in self.conn.execute("SELECT item_id, seller_key, template_key, kind FROM items").fetchall():
            sk, tk, kind = row["seller_key"] or "", row["template_key"] or "", row["kind"]
            new_kind = kind
            hide = False
            if sk in rules["sellers"] or tk in rules["templates"]:
                new_kind = "supply"
            elif sk in rules["hide_sellers"]:
                hide = True
            elif sk in rules["demand_sellers"]:
                new_kind = "demand"
            if new_kind != kind:
                self.conn.execute("UPDATE items SET kind=? WHERE item_id=?", (new_kind, row["item_id"]))
                changed += 1
            if hide:
                self.conn.execute("UPDATE items SET hidden=1 WHERE item_id=?", (row["item_id"],))
        self.conn.commit()
        return {"changed": changed, "rules": {k: len(v) for k, v in rules.items()}}

    def set_hidden(self, item_id: str, hidden: bool = True) -> None:
        self.conn.execute("UPDATE items SET hidden=? WHERE item_id=?", (1 if hidden else 0, item_id))
        self.conn.commit()

    # ---------- 查询 ----------
    def query(self, q: str = "", category: str = "", hours=None, starred: bool = False,
              local_only: bool = True, limit: int = 30, offset: int = 0,
              kind: str = "", exclude_lead: bool = True, sort: str = "score",
              minutes=None, district: str = "") -> dict:
        where, args = ["hidden = 0"], []
        if q:
            where.append("(title LIKE ? OR desc LIKE ? OR location LIKE ?)")
            like = "%" + q + "%"
            args += [like, like, like]
        if category:
            where.append("categories LIKE ?")
            args.append('%"' + category + '"%')
        if kind:
            where.append("kind = ?")
            args.append(kind)
        elif exclude_lead:
            where.append("COALESCE(kind,'') != 'lead'")
        if hours:
            where.append("first_seen_ts >= ?")
            args.append(_now() - int(hours) * 3600)
        if minutes:
            where.append("(COALESCE(publish_ts, first_seen_ts)) >= ?")
            args.append(_now() - int(minutes) * 60)
        if starred:
            where.append("starred = 1")
        if district:
            where.append("COALESCE(district,'') = ?")
            args.append(district)
        if local_only:
            where.append("local_level IN ('county','city')")
        sql_where = " AND ".join(where)
        # 望都县永远排最前（客户的核心区域），其余按时间/分数
        county_first = "CASE WHEN local_level='county' THEN 0 ELSE 1 END, "
        order = (county_first + "COALESCE(publish_ts, first_seen_ts) DESC, first_seen_ts DESC"
                 if sort == "publish" else
                 county_first + "score DESC, COALESCE(publish_ts, first_seen_ts) DESC")
        total = self.conn.execute("SELECT COUNT(*) c FROM items WHERE " + sql_where, args).fetchone()["c"]
        rows = self.conn.execute(
            "SELECT * FROM items WHERE " + sql_where + " ORDER BY " + order + " LIMIT ? OFFSET ?",
            args + [int(limit), int(offset)],
        ).fetchall()
        return {"total": total, "items": [self._to_dict(r) for r in rows]}

    def get(self, item_id: str):
        row = self.conn.execute("SELECT * FROM items WHERE item_id=?", (item_id,)).fetchone()
        return self._to_dict(row) if row else None

    def known(self) -> dict:
        """已入库的 item_id -> publish_ts，用来跳过重复的详情请求。"""
        return {row["item_id"]: row["publish_ts"]
                for row in self.conn.execute("SELECT item_id, publish_ts FROM items")}

    def stats(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) c FROM items WHERE hidden=0").fetchone()["c"]
        today = self.conn.execute(
            "SELECT COUNT(*) c FROM items WHERE hidden=0 AND first_seen_ts >= ?",
            (_now() - 86400,),
        ).fetchone()["c"]
        fresh = self.conn.execute(
            "SELECT COUNT(*) c FROM items WHERE hidden=0 AND COALESCE(publish_ts, first_seen_ts) >= ?",
            (_now() - 3600,),
        ).fetchone()["c"]
        cats, kinds, districts = {}, {}, {}
        for row in self.conn.execute(
                "SELECT categories, kind, district FROM items WHERE hidden=0").fetchall():
            d = row["district"] or "未知"
            districts[d] = districts.get(d, 0) + 1
            try:
                for c in json.loads(row["categories"] or "[]"):
                    cats[c] = cats.get(c, 0) + 1
            except Exception:
                pass
            k = row["kind"] or "unknown"
            kinds[k] = kinds.get(k, 0) + 1
        last = self.conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        return {"total": total, "today": today, "fresh": fresh, "categories": cats,
                "kinds": kinds, "districts": districts,
                "last_run": (dict(last) if last else None)}

    def export_csv(self, path) -> int:
        rows = self.conn.execute(
            "SELECT * FROM items WHERE hidden=0 ORDER BY first_seen_ts DESC"
        ).fetchall()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["item_id", "标题", "价格", "地区", "性质", "分类", "分数", "卖家",
                        "网页链接", "App链接", "首次发现", "发布时间", "命中理由", "搜索词"])
            for r in rows:
                d = self._to_dict(r)
                w.writerow([d["item_id"], d["title"], d["price"], d["location"], d["kind"],
                            "、".join(d["categories"]), d["score"], d["seller"], d["url"],
                            d["app_url"], d["first_seen_ts"], d["publish_ts"],
                            "；".join(d["reasons"]), d["keyword"]])
        return len(rows)

    @staticmethod
    def _to_dict(row) -> dict:
        d = dict(row)
        for k in ("categories", "hits", "reasons", "kind_reasons"):
            try:
                d[k] = json.loads(d.get(k) or "[]")
            except Exception:
                d[k] = []
        d["starred"] = bool(d.get("starred"))
        return d

    def close(self) -> None:
        self.conn.close()
