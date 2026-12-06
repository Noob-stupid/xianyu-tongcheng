# -*- coding: utf-8 -*-
"""Android(Chaquopy) 侧 Python 桥：与 HTTP 层共用同一个 Router，语义完全一致。

Java/Kotlin 侧：
    PyObject m = Python.getInstance().getModule("core.bridge");
    m.callAttr("init", filesDir);                       // 数据目录
    m.callAttr("handle", "GET", "/api/state", "", "")   // -> JSON 字符串
"""
from __future__ import annotations

import json
from pathlib import Path

from . import config as config_mod
from .service import Service

_service = None
_router = None


def init(data_dir: str) -> None:
    """指定数据目录（Android 上是 App 私有目录），必须在使用前调用一次。"""
    global _service, _router
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    config_mod.DATA_DIR = root
    config_mod.CONFIG_PATH = root / "config.json"
    config_mod.DB_PATH = root / "fish.db"
    _service = None
    _router = None


def get_service() -> Service:
    global _service
    if _service is None:
        _service = Service()
    return _service


def get_router():
    global _router
    if _router is None:
        from .api import Router  # 与桌面端共用同一张路由表

        _router = Router(get_service())
    return _router


def reset() -> None:
    global _service, _router
    _service = None
    _router = None


def set_cookie(text: str) -> str:
    """App 内登录后，把 WebView 里拿到的 Cookie 存下来（和设置里粘贴是同一套逻辑）。"""
    try:
        res = get_service().import_cookie(text or "")
        return json.dumps({"ok": True, **res}, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)


def handle(method: str, path: str, body_json: str = "", query_json: str = "") -> str:
    """返回 JSON 字符串；任何异常都转成 {ok:false,error}，不把堆栈甩给界面。"""
    try:
        body = json.loads(body_json) if body_json else {}
        query = json.loads(query_json) if query_json else {}
        status, payload = get_router().dispatch((method or "GET").upper(), path or "/", query, body)
        if status >= 400:
            return json.dumps({"ok": False, "error": payload.get("error") or "出错了"},
                              ensure_ascii=False)
        return json.dumps(payload, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001 - 边界层兜底
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
