# -*- coding: utf-8 -*-
"""BH_cgyy · 纯 API 直连引擎
======================================================================
把 ykeon46/cgyy 里**最拖时间的两个环节**改成"直连签名 HTTP"，不再走页面渲染：
  1) 查空场：GET /api/reservation/day/info（直接拿 JSON 排期，跳过整页刷新 + DOM 翻页）
  2) 提交：POST /api/reservation/order/info + 点选验证码(get/check, AES-ECB)
          + POST /api/reservation/order/submit（带 captchaToken/captchaVerification/orderPin）

签名与接口协议来自前端逆向，与 BH_CGYY(wanghao6736) 一致：
  sign = MD5( prefix + path + Σ排序(k+v) + "{ts} {prefix}" )
  - app-key / timestamp(ms) / sign / cgAuthorization 头
  - 点选验证码：GET /api/captcha/get -> repData{secretKey,token,wordList,originalImageBase64}
                solve 出坐标 -> AES-ECB(secretKey) 加密 -> POST /api/captcha/check -> repData.result
  - 提交：captchaVerification = AES-ECB(token---pointJson)，orderPin = AES-CBC(x,y)

只负责"查空场 + 下单"，登录态/付款/通知仍用原脚本（其余不改）。
任何一步不满足条件都会抛 FastApiError（带 order_created 标识），调用方可安全回退页面流程。
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import random
import re
import time
import uuid
from dataclasses import dataclass
from typing import Optional

import requests

LOG = logging.getLogger('cgyy')

BASE_URL = "https://cgyy.buaa.edu.cn/venue-server"
DOMAIN = "https://cgyy.buaa.edu.cn"
# 逆向得到的签名常量（与 sniper_api.py 一致）
DEFAULT_PREFIX = "c640ca392cd45fb3a55b00a63a86c618"
DEFAULT_APP_KEY = "8fceb735082b5a529312040b58ea780b"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
CAPTCHA_W, CAPTCHA_H = 310, 155


class FastApiError(RuntimeError):
    """纯 API 流程失败。order_created=True 表示订单可能已生成，切勿再页面重复下单。"""
    def __init__(self, message: str, *, order_created: bool = False):
        super().__init__(message)
        self.order_created = order_created


def _md5(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def _aes_ecb_b64(key: bytes, data: bytes) -> str:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    return base64.b64encode(AES.new(key, AES.MODE_ECB).encrypt(pad(data, AES.block_size))).decode()


def _aes_cbc_hex(key: bytes, iv: bytes, data: bytes) -> str:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    return AES.new(key, AES.MODE_CBC, iv).encrypt(pad(data, AES.block_size)).hex()


def _key_bytes(value: str) -> bytes:
    """把配置里的 key/iv 字符串转成 bytes：32 位十六进制按 hex 解，否则按 utf-8。"""
    value = (value or "").strip()
    if len(value) == 32:
        try:
            return bytes.fromhex(value)
        except ValueError:
            pass
    return value.encode("utf-8")


def _monday_of(date_str: str) -> str:
    """目标日期所在周的周一（YYYY-MM-DD），作为 weekStartDate 默认值。"""
    import datetime
    try:
        d = datetime.date.fromisoformat(date_str)
    except Exception:
        d = datetime.date.today()
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


@dataclass
class DayCache:
    site_id: int
    date: str
    token: str
    week_start: str
    raw: dict


class FastClient:
    def __init__(self, *, base_url: str = BASE_URL, prefix: str = DEFAULT_PREFIX,
                 app_key: str = DEFAULT_APP_KEY, orderpin_key: str = "", orderpin_iv: str = "",
                 week_start_override: str = "", reservation_type: str = "",
                 captcha_delay_min: float = 1.0, captcha_delay_max: float = 2.5):
        self.base = base_url.rstrip("/")
        self.prefix = prefix
        self.app_key = app_key
        self.orderpin_key = _key_bytes(orderpin_key) if orderpin_key else b""
        self.orderpin_iv = _key_bytes(orderpin_iv) if orderpin_iv else b""
        self.week_start_override = (week_start_override or "").strip()
        self.reservation_type = reservation_type
        self.captcha_delay_min = float(captcha_delay_min)
        self.captcha_delay_max = float(captcha_delay_max)
        self.token: Optional[str] = None
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept": "application/json, text/plain, */*"})

    # ---------------- 会话接管 ----------------
    def adopt_from_page(self, page) -> bool:
        """复用已登录的 Playwright 页面：拷贝 cookie + 拿 access_token，避免二次登录。"""
        try:
            ctx = page.context
            for c in ctx.cookies():
                try:
                    self.s.cookies.set(c["name"], c["value"], domain=c.get("domain"))
                except Exception:
                    pass
        except Exception as e:
            LOG.debug("adopt cookies 失败: %s", e)
        tok = None
        # 1) 首选：用浏览器已有的 sso cookie 换 token（复用同一会话，不会二次登录）
        sso = self.s.cookies.get("sso_buaa_token")
        if sso:
            try:
                r = self.api("/api/login", {}, "POST", headers={"sso-token": sso})
                tok = ((r.get("data") or {}).get("token") or {}).get("access_token")
            except Exception as e:
                LOG.debug("sso 换 token 失败: %s", e)
        # 2) 其次：页面 localStorage/sessionStorage 里的 JWT
        if not tok:
            try:
                store = page.evaluate("""() => { const o={}; for (const s of [window.localStorage, window.sessionStorage]) { try { for (let i=0;i<s.length;i++){ const k=s.key(i); o[k]=s.getItem(k); } } catch(e){} } return o; }""")
                for k, v in (store or {}).items():
                    if isinstance(v, str) and v.startswith("eyJ"):
                        tok = v
                        break
            except Exception as e:
                LOG.debug("读取 localStorage 失败: %s", e)
        self.token = tok
        LOG.info("fast_api 接管会话：token=%s", (tok[:10] + "…") if tok else "无(将仅用cookie)")
        return bool(tok)

    # ---------------- 签名请求 ----------------
    def api(self, path: str, data: Optional[dict] = None, method: str = "GET",
            *, sign_keys=None, headers: Optional[dict] = None) -> dict:
        data = dict(data or {})
        ts = int(time.time() * 1000)
        if method == "GET":
            data["nocache"] = ts
            if path.endswith("/api/captcha/get"):
                data["ts"] = ts
        if sign_keys is not None:
            sub = {k: data[k] for k in sign_keys if k in data}
        else:
            sub = data
        parts = [f"{k}{sub[k]}" for k in sorted(sub)
                 if sub[k] is not None and sub[k] != "" and not isinstance(sub[k], (dict, list))]
        sign = _md5(self.prefix + path + "".join(parts) + f"{ts} {self.prefix}")
        hdr = {
            "app-key": self.app_key, "timestamp": str(ts), "sign": sign,
            "Accept": "application/json, text/plain, */*", "User-Agent": UA,
            "Referer": DOMAIN + "/venue/home",
        }
        if self.token:
            hdr["cgAuthorization"] = self.token
            hdr["cgappauthorization"] = self.token
        if headers:
            hdr.update(headers)
        url = self.base + path
        if method == "GET":
            r = self.s.get(url, params={k: v for k, v in data.items() if v is not None}, headers=hdr, timeout=15)
        else:
            form = {}
            for k, v in data.items():
                if v is None:
                    continue
                form[k] = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
            r = self.s.post(url, data=form, headers=hdr, timeout=15)
        try:
            return r.json()
        except Exception:
            return {"_status": r.status_code, "_raw": r.text[:400]}

    # ---------------- 查空场 ----------------
    def day_info(self, site_id: int, date: str, *, has_reserve_info: bool = False) -> dict:
        params = {"venueSiteId": site_id, "searchDate": date}
        if has_reserve_info:
            params["hasReserveInfo"] = 1
        resp = self.api("/api/reservation/day/info", params, "GET")
        if resp.get("code") != 200:
            raise FastApiError(f"day/info 失败: {resp.get('code')} {resp.get('message')}")
        return resp.get("data") or {}

    def slots_from_day_info(self, d: dict, date: str) -> list:
        """把 day/info 的排期转成 available_choice() 认识的结构（court/start/end/classes + spaceId/timeId）。"""
        table = d.get("spaceTimeInfo") or []
        spd = d.get("reservationDateSpaceInfo") or {}
        tinfo = {}
        for t in table:
            tid = t.get("id")
            if tid is None:
                continue
            bt = str(t.get("beginTime") or "")[:5]
            et = str(t.get("endTime") or "")[:5]
            tinfo[str(tid)] = (bt, et)
        try:
            total = int(d.get("reservationTotalNum") or 1)
        except Exception:
            total = 1
        slots = []
        for sp in (spd.get(date) or []):
            if not isinstance(sp, dict):
                continue
            space_id = sp.get("id")
            name = str(sp.get("spaceName") or "")
            for tid, (bt, et) in tinfo.items():
                cell = sp.get(tid)
                if not isinstance(cell, dict):
                    continue
                status = cell.get("reservationStatus")
                already = cell.get("alreadyNum") or 0
                try:
                    free = int(status) == 1 and int(already) < total
                except Exception:
                    free = False
                cell_fee = cell.get("orderFee") if isinstance(cell, dict) else None
                price_text = None
                try:
                    if cell_fee is not None:
                        price_text = "￥%g元" % float(cell_fee)
                except Exception:
                    price_text = None
                slots.append({
                    "court": name, "start": bt, "end": et,
                    "classes": ["free"] if free else [],
                    "spaceId": space_id, "timeId": int(tid), "venueSpaceGroupId": None,
                    "orderFee": cell_fee, "text": price_text,
                })
        return slots

    # ---------------- 验证码 ----------------
    def fetch_captcha(self):
        cid = "point-" + str(uuid.uuid4())
        resp = self.api("/api/captcha/get", {"captchaType": "clickWord", "clientUid": cid}, "GET")
        rep = ((resp.get("data") or {}).get("repData")) or {}
        secret = rep.get("secretKey")
        token = rep.get("token")
        words = rep.get("wordList") or []
        image_b64 = rep.get("originalImageBase64") or ""
        if not (secret and token and words and image_b64):
            raise FastApiError(f"验证码获取失败: {json.dumps(resp, ensure_ascii=False)[:200]}")
        if "base64," in image_b64:
            image_b64 = image_b64.split("base64,", 1)[1]
        return str(secret), str(token), [str(w) for w in words], base64.b64decode(image_b64)

    def solve_captcha(self, solver) -> tuple:
        """solver: Text_select_captcha.TextCaptchaSolver（有 recognize(png, hint) 方法）。
        返回 (captchaToken, captchaVerification)。会对图片自动重取重识别若干次。"""
        import io
        from PIL import Image
        last = None
        for _ in range(8):
            secret, token, words, png = self.fetch_captcha()
            hint = "请依次点击【" + "".join(words) + "】"
            try:
                points, confidence = solver.recognize(png, hint)
            except Exception as e:
                last = e
                LOG.info("验证码识别不足(%s)，重取。", e)
                continue
            try:
                w, h = Image.open(io.BytesIO(png)).size
            except Exception:
                w, h = CAPTCHA_W, CAPTCHA_H
            pos = [{"x": int(round(CAPTCHA_W * x / w)), "y": int(round(CAPTCHA_H * y / h))} for x, y in points]
            plaintext = json.dumps(pos, separators=(",", ":"))
            key = secret.encode("utf-8")
            point_json = _aes_ecb_b64(key, plaintext.encode("utf-8"))
            # 已用真实页面抓包(离线比对)确认：captchaVerification = AES-ECB(secretKey, token + "---" + 明文点选JSON)
            verify_json = _aes_ecb_b64(key, f"{token}---{plaintext}".encode("utf-8"))
            # ★关键★ 反机器人"人机延时"：get 到 check 之间必须间隔 1~2.5 秒，
            # 否则 /check 虽返回 result:true，但 order/submit 会判 250"验证码非法校验"。
            time.sleep(random.uniform(self.captcha_delay_min, self.captcha_delay_max))
            chk = self.api("/api/captcha/check",
                           {"captchaType": "clickWord", "pointJson": point_json, "token": token}, "POST")
            rep = ((chk.get("data") or {}).get("repData")) or {}
            if chk.get("code") == 200 and rep.get("result"):
                LOG.info("验证码通过(置信度 %.3f)。", confidence)
                return token, verify_json
            last = FastApiError(f"验证码校验未通过: {json.dumps(chk, ensure_ascii=False)[:160]}")
            LOG.info("验证码校验未通过，重取。")
        raise FastApiError(f"验证码连续失败: {last}")

    # ---------------- orderPin ----------------
    def build_order_pin(self) -> str:
        if not self.orderpin_key or not self.orderpin_iv:
            return ""
        x = random.randint(1000, 1150)
        y = random.randint(600, 700)
        return _aes_cbc_hex(self.orderpin_key, self.orderpin_iv, f"{x},{y}".encode("utf-8"))

    # ---------------- 提交 ----------------
    def buddy_ids_from_day(self, d: dict, candidates) -> Optional[str]:
        """按页面候选序号(candidates 1-based)从 day_info.orderParamView.buddyList 取同伴 id。"""
        if not candidates:
            return None
        bl = ((d.get("orderParamView") or {}).get("buddyList")) or []
        ids = []
        for idx in candidates:
            try:
                i = int(idx) - 1
                if 0 <= i < len(bl):
                    ids.append(str(bl[i].get("id")))
            except Exception:
                continue
        return ",".join(ids) if ids else None

    def buddy_ids_from_api(self, candidates) -> Optional[str]:
        """day_info 没有 buddyList 时，从 /api/buddies 按 candidates(1-based) 取同伴 id。"""
        if not candidates:
            return None
        r = self.api("/api/buddies", {"page": -1, "size": -1}, "GET")
        data = r.get("data")
        lst = data.get("content") if isinstance(data, dict) else data
        if not isinstance(lst, list):
            return None
        ids = []
        for idx in candidates:
            try:
                b = lst[int(idx) - 1]
                if b.get("id") is not None:
                    ids.append(str(b.get("id")))
            except Exception:
                continue
        return ",".join(ids) if ids else None

    def submit(self, site_id: int, date: str, chosen: list, *, week_start: str, day_token: str,
               phone: str, buddy_ids: Optional[str], solver, cap: Optional[tuple] = None) -> dict:
        # 抓包确认：weekStartDate 就是预约日期本身（不是周一）
        week_start = (week_start or "").strip() or self.week_start_override or date
        # 抓包确认：reservationOrderJson = [{"spaceId":"<str>","timeId":"<str>"}]（字符串、无 group 字段）
        order_json = json.dumps(
            [{"spaceId": str(c["spaceId"]), "timeId": str(c["timeId"])} for c in chosen],
            separators=(",", ":"), ensure_ascii=False)
        # 金额：按选中场地的 orderFee 求和，整数值用 int（对齐抓包 orderPrice=25）
        try:
            order_price = sum(float(c.get("orderFee") or 0) for c in chosen) or None
        except Exception:
            order_price = None
        if order_price is not None and float(order_price).is_integer():
            order_price = int(order_price)
        # 1) 先过点选验证码（拿到 captchaToken / captchaVerification）
        cap_token, cap_ver = cap if cap else self.solve_captcha(solver)
        # 2) 直接提交（抓包确认：没有 order/info，直接 order/submit；reservationType=-1）
        payload = {
            "captchaToken": cap_token, "captchaVerification": cap_ver,
            "phone": phone or "",
            "reservationDate": date, "reservationOrderJson": order_json,
            "venueSiteId": site_id, "weekStartDate": week_start,
            "reservationType": self.reservation_type if self.reservation_type not in (None, "") else -1,
        }
        if order_price is not None:
            payload["orderPrice"] = order_price
        pin = self.build_order_pin()
        if pin:
            payload["orderPin"] = pin
        if buddy_ids:
            payload["buddyIds"] = buddy_ids
            payload["buddyUids"] = ""
        sign_keys = ["buddyIds", "captchaToken", "captchaVerification", "orderPin", "orderPrice",
                     "phone", "reservationDate", "reservationOrderJson", "reservationType",
                     "venueSiteId", "weekStartDate"]
        sub = self.api("/api/reservation/order/submit", payload, "POST", sign_keys=sign_keys)
        LOG.info("order/submit resp: %s", json.dumps(sub, ensure_ascii=False)[:300])
        if not isinstance(sub, dict) or "code" not in sub:
            raise FastApiError(f"order/submit 响应异常(可能是登录/会话问题): {json.dumps(sub, ensure_ascii=False)[:200]}")
        sd = sub.get("data") or {}
        if sub.get("code") == 200 and (sd.get("tradeNo") or sd.get("id")):
            return sd
        raise FastApiError(f"submit 未成功: {sub.get('code')} {sub.get('message')}", order_created=False)

    def order_detail(self, trade_no: str) -> dict:
        return self.api("/api/venue/finances/order/detail", {"venueTradeNo": trade_no}, "GET")

    def order_pay(self, trade_no: str, pay_type: int = 13, is_app: int = 0) -> dict:
        return self.api("/api/venue/finances/order/pay",
                        {"payType": pay_type, "venueTradeNo": trade_no, "isApp": is_app}, "POST")

    # ---------------- 独立 CAS 登录（供 probe / 无浏览器场景） ----------------
    def login_cas(self, user: str, password: str) -> str:
        url = "https://sso.buaa.edu.cn/login?service=" + requests.utils.quote(self.base + "/sso/manageLogin", safe="")
        r = self.s.get(url, timeout=15, headers={"User-Agent": UA})
        m = (re.search(r'name="execution"[^>]*value="([^"]*)"', r.text)
             or re.search(r'value="([^"]*)"[^>]*name="execution"', r.text))
        if not m:
            raise FastApiError("CAS 登录页未找到 execution（可能改版）")
        self.s.post(url, timeout=15, headers={"User-Agent": UA, "Referer": url, "Origin": "https://sso.buaa.edu.cn"},
                    data={"username": user, "password": password, "type": "username_password",
                          "execution": m.group(1), "_eventId": "submit", "submit": "LOGIN"})
        sso_tok = self.s.cookies.get("sso_buaa_token")
        if not sso_tok:
            raise FastApiError("CAS 未获得 sso_buaa_token（账号密码或网络问题）")
        r = self.api("/api/login", {}, "POST", headers={"sso-token": sso_tok})
        tok = ((r.get("data") or {}).get("token") or {}).get("access_token")
        if not tok:
            raise FastApiError("换 access_token 失败: " + json.dumps(r, ensure_ascii=False)[:200])
        self.token = tok
        return tok

    def resolve_site_id(self, venue: str, config: dict) -> int:
        """场馆名 -> venueSiteId。优先 config.fast_api_sites 映射；否则要求显式 fast_api_site_id。"""
        mapping = config.get("fast_api_sites") or {}
        if isinstance(mapping, dict):
            for name, sid in mapping.items():
                if name and (name in venue or venue in name):
                    return int(sid)
        if config.get("fast_api_site_id"):
            return int(config["fast_api_site_id"])
        raise FastApiError(
            f"未配置场馆 {venue} 的 venueSiteId，请在 config 里加 fast_api_sites: {{'{venue}': 站点ID}}")


def _probe_main():
    """自检：python fast_api.py --user 学号 --password 密码 --site 39 [--captcha-repo artifacts\\Text_select_captcha]
    只读探测：登录→day/info→列出可约时段；给了 captcha-repo 还会跑一遍验证码识别。不下单。"""
    import argparse
    import datetime
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    ap = argparse.ArgumentParser(description='BH_cgyy fast_api 自检（只读，不下单）')
    ap.add_argument('--user', default=os.getenv('BUAA_SSO_USER', ''))
    ap.add_argument('--password', default=os.getenv('BUAA_SSO_PASSWORD', ''))
    ap.add_argument('--site', type=int, default=39)
    ap.add_argument('--days', type=int, default=2)
    ap.add_argument('--date', default='')
    ap.add_argument('--captcha-repo', default='')
    ap.add_argument('--captcha-font', default=r'C:\Windows\Fonts\msyh.ttc')
    a = ap.parse_args()
    if not a.user or not a.password:
        print('请用 --user/--password 或环境变量 BUAA_SSO_USER/BUAA_SSO_PASSWORD 提供账号')
        return
    date = a.date or (datetime.date.today() + datetime.timedelta(days=a.days)).isoformat()
    fc = FastClient()
    fc.login_cas(a.user, a.password)
    d = fc.day_info(a.site, date)
    sp = d.get('siteParam') or {}
    print('站点信息:', {k: sp.get(k) for k in ('campusName', 'venueName', 'siteName', 'buddyNumMin')})
    slots = fc.slots_from_day_info(d, date)
    from collections import Counter
    cnt = Counter(s['start'] for s in slots if 'free' in s['classes'])
    print('日期', date, '每时段可约场地数:', dict(sorted(cnt.items())))
    print('weekStartDate=', d.get('weekStartDate'), 'day_token=', str(d.get('token'))[:10])
    if a.captcha_repo:
        try:
            from pathlib import Path
            from text_captcha import TextCaptchaSolver
            solver = TextCaptchaSolver(Path(a.captcha_repo), Path(a.captcha_font))
            tok, ver = fc.solve_captcha(solver)
            print('验证码通过: token=', tok[:10], 'verification_len=', len(ver))
        except Exception as e:
            print('验证码失败:', e)
    print('probe 完成（未下单）。')


if __name__ == '__main__':
    _probe_main()
