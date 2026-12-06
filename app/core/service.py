# -*- coding: utf-8 -*-
"""服务门面：桌面 HTTP 层与（后续）Android 桥接层共用同一套方法。"""
from __future__ import annotations

import threading
import time
import traceback

from . import config as config_mod
from .fetcher import Fetcher
from .mtop import MtopError, parse_curl
from .store import Store


class Service:
    def __init__(self, auto_watch: bool = True):
        self.cfg = config_mod.load()
        self.store = Store(config_mod.DB_PATH)
        self._lock = threading.Lock()
        self._thread = None
        self._watch_thread = None
        self._watch_stop = threading.Event()
        self._watch_last = 0
        self._progress = {
            "running": False, "phase": "", "keyword": "", "page": 0, "pages": 0,
            "done": 0, "total": 0, "message": "尚未开始", "errors": [],
            "started_ts": 0, "finished_ts": 0, "result": None,
        }
        if auto_watch and (self.cfg.get("watch") or {}).get("enabled"):
            self._ensure_watch()

    # ---------- 状态 ----------
    def state(self) -> dict:
        watch = self.cfg.get("watch") or {}
        return {
            "config": config_mod.public_view(self.cfg),
            "progress": dict(self._progress),
            "stats": self.store.stats(),
            "watch": {
                "enabled": bool(watch.get("enabled")),
                "interval_seconds": int(watch.get("interval_seconds") or 180),
                "last_run": self._watch_last,
            },
        }

    # ---------- 自动轮询 ----------
    def set_watch(self, enabled: bool = True, interval_seconds=None) -> dict:
        watch = self.cfg.setdefault("watch", {})
        watch["enabled"] = bool(enabled)
        if interval_seconds:
            watch["interval_seconds"] = max(60, int(interval_seconds))
        config_mod.save(self.cfg)
        if watch["enabled"]:
            self._ensure_watch()
        else:
            self._watch_stop.set()
        return {"enabled": watch["enabled"], "interval_seconds": watch["interval_seconds"]}

    def _ensure_watch(self) -> None:
        if self._watch_thread and self._watch_thread.is_alive():
            return
        self._watch_stop.clear()
        self._watch_thread = threading.Thread(target=self._watch_loop, daemon=True)
        self._watch_thread.start()

    def _watch_loop(self) -> None:
        """空闲时按间隔触发抓取；抓取中则跳过这一轮，不排队堆积。"""
        while not self._watch_stop.is_set():
            interval = int((self.cfg.get("watch") or {}).get("interval_seconds") or 180)
            if not self._progress.get("running"):
                try:
                    self.refresh_async()
                    self._watch_last = int(time.time())
                except Exception:
                    pass
            self._watch_stop.wait(max(60, interval))

    def save_settings(self, patch: dict) -> dict:
        self.cfg = config_mod.update(patch or {})
        return config_mod.public_view(self.cfg)

    def import_cookie(self, text: str, user_agent: str = "") -> dict:
        text = (text or "").strip()
        if not text:
            raise MtopError("内容为空")
        user_agent = (user_agent or "").strip()
        if text.lower().startswith("curl") or "-H" in text or "--cookie" in text:
            parsed = parse_curl(text)
            cookie = parsed["cookie"]
            user_agent = user_agent or parsed["user_agent"]
            source = "curl"
        else:
            cookie, source = text, "cookie"
        if "_m_h5_tk" not in cookie:
            hint = "（没有 _m_h5_tk 通常也能跑，第一次请求会自动换新；但最好在 goofish.com 搜一次再复制）"
        else:
            hint = ""
        self.cfg["crawl"]["cookie"] = cookie
        if user_agent:
            self.cfg["crawl"]["user_agent"] = user_agent
        config_mod.save(self.cfg)
        return {"ok": True, "source": source, "has_cookie": True,
                "cookie_length": len(cookie), "note": hint}

    # ---------- 抓取 ----------
    def refresh_async(self, keywords=None, pages=None, dump_raw: bool = False) -> dict:
        with self._lock:
            if self._progress["running"]:
                return {"started": False, "reason": "已在抓取中"}
            self._progress.update({
                "running": True, "phase": "准备", "message": "开始抓取",
                "done": 0, "total": 0, "errors": [], "result": None,
                "started_ts": int(time.time()), "finished_ts": 0,
            })
        self._thread = threading.Thread(
            target=self._run, args=(keywords, pages, dump_raw), daemon=True)
        self._thread.start()
        return {"started": True}

    def _run(self, keywords, pages, dump_raw) -> None:
        def on_step(info):
            self._progress.update({k: v for k, v in info.items() if v is not None})
            self._progress["message"] = (
                f"{info.get('phase','抓取')} {info.get('keyword','')} "
                f"第{info.get('page','')}页" if info.get("keyword")
                else info.get("phase", "抓取"))

        try:
            fetcher = Fetcher(self.cfg, self.store, on_step=on_step)
            summary = fetcher.run(keywords=keywords, pages=pages, dump_raw=dump_raw)
            if summary.get("cookie"):
                self.cfg["crawl"]["cookie"] = summary["cookie"]
                config_mod.save(self.cfg)
            self._progress.update({
                "running": False, "phase": "完成",
                "message": f"抓取 {summary['fetched']} 条，相关 {summary['relevant']} 条，"
                           f"新增 {summary['added']} 条",
                "errors": summary["errors"], "result": {
                    k: summary[k] for k in ("fetched", "relevant", "added", "updated", "keywords")
                },
                "finished_ts": int(time.time()),
            })
        except Exception as exc:  # 任何异常都要落进状态，别让线程静默死掉
            self._progress.update({
                "running": False, "phase": "失败",
                "message": f"抓取出错：{exc}",
                "errors": [traceback.format_exc()],
                "finished_ts": int(time.time()),
            })

    def status(self) -> dict:
        return dict(self._progress)

    # ---------- 数据 ----------
    def list_items(self, q="", category="", hours=None, starred=False, limit=30, offset=0,
                   kind="", sort="score", exclude_lead=True, minutes=None,
                   district="") -> dict:
        return self.store.query(q=q, category=category, hours=hours, starred=starred,
                                limit=limit, offset=offset, kind=kind, sort=sort,
                                exclude_lead=exclude_lead, minutes=minutes,
                                district=district)

    def star(self, item_id: str) -> dict:
        return {"item_id": item_id, "starred": bool(self.store.toggle_star(item_id))}

    def verdict(self, item_id: str, verdict: str) -> dict:
        if verdict not in ("peer", "demand", "hide"):
            raise ValueError("verdict 只能是 peer / demand / hide")
        return self.store.save_verdict(item_id, verdict)

    def hide(self, item_id: str) -> dict:
        self.store.set_hidden(item_id, True)
        return {"ok": True}

    def export_csv(self, path=None) -> dict:
        path = path or (config_mod.DATA_DIR / "export" /
                        f"xianyu-{time.strftime('%Y%m%d-%H%M%S')}.csv")
        n = self.store.export_csv(path)
        return {"path": str(path), "rows": n}
