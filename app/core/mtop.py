# -*- coding: utf-8 -*-
"""闲鱼（goofish.com）H5 mtop 客户端：Cookie + _m_h5_tk 签名直连搜索接口。

签名规则（网页端同款）：
    sign = md5(token + "&" + t + "&" + appKey + "&" + data)
    token = Cookie 里 _m_h5_tk 的下划线前部分
    t     = 毫秒时间戳，data = 紧凑 JSON 字符串（与真正发出去的那串完全一致）

注意：这是你自己账号的登录态在本地做请求，请控制频率，别把账号跑进风控。
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import ssl
import time
import urllib.parse
import urllib.request

from .parse import ret_ok

APP_KEY = "34839810"
H5_HOST = "https://h5api.m.goofish.com/h5"
SEARCH_API = "mtop.taobao.idlemtopsearch.pc.search"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

TOKEN_ERRORS = (
    "FAIL_SYS_TOKEN_EMPTY",
    "FAIL_SYS_TOKEN_ILLEGAL",
    "FAIL_SYS_TOKEN_EXOIRED",
    "FAIL_SYS_TOKEN_EXPIRED",
    "FAIL_SYS_SESSION_EXPIRED",
)


class MtopError(RuntimeError):
    def __init__(self, message: str, code: str = "", hint: str = ""):
        super().__init__(message)
        self.code = code
        self.hint = hint


def parse_cookie_string(text: str) -> dict:
    cookies = {}
    for part in re.split(r"[;\n]", text or ""):
        part = part.strip()
        if not part or "=" not in part:
            continue
        k, v = part.split("=", 1)
        k, v = k.strip(), v.strip()
        if k:
            cookies[k] = v
    return cookies


def cookie_header(cookies: dict) -> str:
    return "; ".join(f"{k}={v}" for k, v in cookies.items() if v)


def parse_curl(text: str) -> dict:
    """从「复制为 cURL」里抽出 Cookie / User-Agent。"""
    text = text or ""
    cookie = ""
    ua = ""
    m = re.search(r"-H\s+'([Cc]ookie):\s*([^']*)'", text) or \
        re.search(r'-H\s+"([Cc]ookie):\s*([^"]*)"', text)
    if m:
        cookie = m.group(2)
    else:
        m = re.search(r"(?:-b|--cookie)\s+'([^']*)'", text) or \
            re.search(r'(?:-b|--cookie)\s+"([^"]*)"', text)
        if m:
            cookie = m.group(1)
    m = re.search(r"-H\s+'([Uu]ser-[Aa]gent):\s*([^']*)'", text) or \
        re.search(r'-H\s+"([Uu]ser-[Aa]gent):\s*([^"]*)"', text)
    if m:
        ua = m.group(2)
    if not cookie:
        raise MtopError("没从这段内容里找到 Cookie，请确认复制的是带 Cookie 的 cURL")
    return {"cookie": cookie.strip(), "user_agent": ua.strip()}


class MtopClient:
    def __init__(self, cookie: str = "", user_agent: str = "", timeout: int = 20):
        self.cookies = parse_cookie_string(cookie)
        self.user_agent = user_agent or DEFAULT_UA
        self.timeout = timeout

    # ---------- Cookie / Token ----------
    def token(self) -> str:
        raw = self.cookies.get("_m_h5_tk", "")
        return raw.split("_")[0] if raw else ""

    @property
    def cookie_str(self) -> str:
        return cookie_header(self.cookies)

    def _absorb(self, headers) -> None:
        try:
            raws = headers.get_all("Set-Cookie") or []
        except Exception:
            raws = []
        for raw in raws:
            head = raw.split(";", 1)[0]
            if "=" not in head:
                continue
            k, v = head.split("=", 1)
            k, v = k.strip(), v.strip()
            if k:
                self.cookies[k] = v

    # ---------- HTTP ----------
    def _get(self, url: str) -> tuple[int, str]:
        req = urllib.request.Request(url, headers={
            "User-Agent": self.user_agent,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": "https://www.goofish.com/",
            "Cookie": self.cookie_str,
        })
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=self.timeout, context=ctx) as resp:
            raw = resp.read()
            if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
                raw = gzip.decompress(raw)
            self._absorb(resp.headers)
            return resp.status, raw.decode("utf-8", "replace")

    def call(self, api: str, data: dict, version: str = "1.0", attempts: int = 3) -> dict:
        data_str = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        last_err = None
        for i in range(attempts):
            t = int(time.time() * 1000)
            token = self.token()
            sign = hashlib.md5(
                f"{token}&{t}&{APP_KEY}&{data_str}".encode("utf-8")
            ).hexdigest()
            query = (
                f"jsv=2.7.2&appKey={APP_KEY}&t={t}&sign={sign}&v={version}"
                "&type=originaljson&accountSite=xianyu&dataType=json"
                "&sessionOption=AutoLoginOnly"
                f"&data={urllib.parse.quote(data_str, safe='')}"
            )
            url = f"{H5_HOST}/{api}/{version}/?{query}"
            try:
                status, body = self._get(url)
            except Exception as exc:  # 网络层
                last_err = MtopError(f"请求失败：{exc}", "NETWORK")
                time.sleep(1.0 + i)
                continue
            try:
                payload = json.loads(body)
            except Exception:
                raise MtopError(f"返回不是 JSON（HTTP {status}）：{body[:200]}", "BAD_RESPONSE")
            ok, code = ret_ok(payload)
            if ok:
                return payload
            up = code.upper()
            if any(up.startswith(e) for e in TOKEN_ERRORS) and i < attempts - 1:
                time.sleep(0.8)
                continue
            raise MtopError(_explain(code), code.split("::")[0], _hint(code))
        if last_err:
            raise last_err
        raise MtopError("请求多次重试仍失败", "UNKNOWN")

    def search(self, keyword: str, page: int = 1, rows: int = 20,
               sort_field: str = "create", sort_value: str = "desc",
               server_city: str = "",
               division: dict | None = None,
               gps: str = "",
               distance_m: str = "",
               search_filter: str = "") -> dict:
        """division: {"province": "河北", "city": "保定", "area": "望都县"}（网页 filter 面板同款）

        网页端把地区筛选放在 extraFilterValue 里（divisionList），把定位放在 userPositionJson，
        gps/customGps 是「纬度,经度」（注意顺序），customDistance 单位是米。
        """
        extra: dict = {}
        if division:
            div = {k: v for k, v in division.items() if v}
            if div:
                extra = {"divisionList": [div], "excludeMultiPlacesSellers": "0",
                         "extraDivision": ""}
        data = {
            "pageNumber": int(page),
            "keyword": keyword,
            "fromFilter": bool(extra or gps or distance_m or search_filter),
            "rowsPerPage": int(rows),
            "sortValue": sort_value,
            "sortField": sort_field,
            "customDistance": str(distance_m or ""),
            "gps": gps,
            "propValueStr": {"searchFilter": search_filter} if search_filter
            else ({"city": server_city} if server_city else {}),
            "customGps": gps,
            "searchReqFromPage": "pcSearch",
            "extraFilterValue": json.dumps(extra, ensure_ascii=False, separators=(",", ":")) if extra else "{}",
            "userPositionJson": "{}",
        }
        return self.call(SEARCH_API, data)


def _explain(code: str) -> str:
    if "RGV587" in code:
        return "被闲鱼风控拦了（RGV587）"
    if "FAIL_SYS_USER_VALIDATE" in code:
        return "需要滑块验证"
    if "SESSION_EXPIRED" in code or "TOKEN" in code:
        return "登录态失效或令牌不对"
    return f"接口返回失败：{code}"


def _hint(code: str) -> str:
    if "RGV587" in code:
        return "常在 Cookie 过期、请求过快或异地登录时出现：重新复制最新 Cookie，隔几分钟再试，或先在浏览器里正常搜一次。"
    if "FAIL_SYS_USER_VALIDATE" in code:
        return "在浏览器打开 goofish.com 完成滑块，再重新复制 Cookie。"
    if "SESSION_EXPIRED" in code or "TOKEN" in code:
        return "到 goofish.com 重新登录后复制 Cookie（要包含 _m_h5_tk 与 cookie2）。"
    return ""
