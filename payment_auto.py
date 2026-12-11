# -*- coding: utf-8 -*-
"""协议化付款（cc-pay 收银台）—— 支持"数字人民币(e-CNY) 付款码被扫"与自动到账轮询。

原理：
  抢到订单后：
    1) 调 cgyy 的 order/pay(payType=13) 拿到 schoolPayUrl（如 https://cashier.cc-pay.cn/cashier?id=...&channel=BUAASSO）
    2) 用 SSO 完成 cc-pay 收银台登录（或用你已登录的 cashier_cookie），拿到收银台会话
    3) GET /transaction?id=<cashierId>            -> 交易(goodsId/money)
       GET /api/pay_ways?payScene=wap&goodsId=..  -> 支付方式列表
       GET /transaction/pay?id=<id>&payWayId=..&phoneNumber=..&ecCode=..  -> 发起支付
          * ecCode = 数字人民币"付款码"(被扫)：商户侧扫你的付款码即可扣款(限额内免密)
    4) 轮询 order/detail 的 payStatus==2 视为已支付。

★真·零交互说明：数字人民币(e-CNY) 强制"钱包本人授权"，公开渠道没有"免密代扣"。
  - 若你在收银台能看到"数字人民币"支付方式并填 `ecCode`(钱包生成的付款码，通常约1分钟轮换)，
    则本引擎可完成"被扫扣款"(小额免密)，属半自动；付款码轮换需你能程序化刷新(需钱包/银行授权)。
  - 如你有商户"协议支付/免密代扣"接口与证书，可在 `protocol_pay()` 处填签名逻辑实现真·自动扣款。
  - 否则最稳的自动化上限＝自动生成付款入口/二维码 + 推送 + 自动轮询到账，最后一下由本人确认。
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, urljoin, urlsplit

import requests

LOG = logging.getLogger('cgyy')
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
CASHIER_UA_MOBILE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 "
                     "(KHTML, like Gecko) Mobile/15E148 MicroMessenger/7.0.1 Language/zh_CN")
ACCEPT_JSON = "application/json, text/plain, */*"


class PaymentAutoError(RuntimeError):
    pass


@dataclass
class CashierParsed:
    origin: str
    cashier_id: str
    channel: str = ""


def parse_cashier_url(url: str) -> CashierParsed:
    parts = urlsplit(url)
    q = parse_qs(parts.query)
    cid = (q.get("id") or [None])[0]
    if not cid:
        raise PaymentAutoError("收银台 URL 缺少 id 参数: %s" % url[:120])
    return CashierParsed(origin=f"{parts.scheme}://{parts.netloc}", cashier_id=str(cid),
                         channel=(q.get("channel") or [""])[0])


class CashierPay:
    def __init__(self, cookie_header: str = "", timeout: float = 15.0):
        self.timeout = timeout
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "accept": ACCEPT_JSON})
        if cookie_header:
            self.apply_cookie(cookie_header)

    def apply_cookie(self, cookie_header: str):
        for part in (cookie_header or "").split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                try:
                    self.s.cookies.set(k.strip(), v.strip())
                except Exception:
                    pass

    def _headers(self, referer: str, accept: str = ACCEPT_JSON, version: str = "v2"):
        return {"accept": accept, "user-agent": UA, "referer": referer, "version": version}

    # ---- 收银台登录（SSO）----
    def bootstrap_cas(self, school_pay_url: str, user: str, password: str) -> bool:
        """尽力完成 cashier 的 SSO 登录拿到 user_id cookie；复杂跳转可能需你用 cashier_cookie 直接提供。"""
        if self.s.cookies.get("user_id"):
            return True
        try:
            r = self.s.get(school_pay_url, allow_redirects=True, timeout=self.timeout)
            # 若落到 CAS 登录页，提交账号密码
            for _ in range(4):
                if "execution" not in (r.text or "") or "sso.buaa.edu.cn" not in r.url:
                    break
                m = (re.search(r'name="execution"[^>]*value="([^"]*)"', r.text)
                     or re.search(r'value="([^"]*)"[^>]*name="execution"', r.text))
                if not m:
                    break
                login_url = r.url
                r = self.s.post(login_url, timeout=self.timeout,
                                headers={"User-Agent": UA, "Referer": login_url, "Origin": "https://sso.buaa.edu.cn"},
                                data={"username": user, "password": password, "type": "username_password",
                                      "execution": m.group(1), "_eventId": "submit", "submit": "LOGIN"})
            # 回跳到收银台
            self.s.get(school_pay_url, allow_redirects=True, timeout=self.timeout)
        except Exception as e:
            LOG.warning("cashier bootstrap 异常: %s", e)
        ok = bool(self.s.cookies.get("user_id"))
        LOG.info("cashier 登录 %s (user_id cookie=%s)", "成功" if ok else "失败", ok)
        return ok

    # ---- 协议接口 ----
    def get_transaction(self, c: CashierParsed, referer: str) -> dict:
        url = f"{c.origin}/transaction?_t=={int(time.time()*1000)}&id={c.cashier_id}"
        return self.s.get(url, headers=self._headers(referer), timeout=self.timeout).json()

    def get_pay_ways(self, c: CashierParsed, goods_id: str, referer: str, scene: str = "wap") -> dict:
        url = f"{c.origin}/api/pay_ways?_t=={int(time.time()*1000)}&payScene={scene}&goodsId={goods_id}"
        return self.s.get(url, headers=self._headers(referer), timeout=self.timeout).json()

    def pay(self, c: CashierParsed, pay_way_id: str, referer: str, phone: str = "", ec_code: str = "") -> dict:
        url = (f"{c.origin}/transaction/pay?_t=={int(time.time()*1000)}&id={c.cashier_id}"
               f"&payWayId={pay_way_id}&phoneNumber={quote(phone or '')}&ecCode={quote(ec_code or '')}")
        return self.s.get(url, headers=self._headers(referer), timeout=self.timeout).json()

    def fetch_wap_page(self, c: CashierParsed, pay_url: str, referer: str) -> str:
        if "redirect_url=" not in pay_url:
            redirect_url = f"{c.origin}/cashier?id={c.cashier_id}&for=wxpay_wap"
            sep = "&" if "?" in pay_url else "?"
            pay_url = f"{pay_url}{sep}redirect_url={quote(redirect_url, safe='')}"
        return self.s.get(pay_url, headers=self._headers(referer, accept="text/html,*/*", version=""),
                          timeout=self.timeout).text


def cashier_cookie_list(school_pay_url: str, user: str, password: str):
    """后端 SSO 登录拿收银台 cookie，返回 Playwright add_cookies 可用的列表。"""
    cp = CashierPay()
    ok = cp.bootstrap_cas(school_pay_url, user, password)
    if not ok:
        return []
    out = []
    for c in cp.s.cookies:
        out.append({"name": c.name, "value": c.value,
                    "domain": c.domain or "cashier.cc-pay.cn", "path": c.path or "/"})
    return out


def _pick_ecny(payways: list, ecny_name: str = ""):
    """挑选数字人民币支付方式，优先"子钱包/token(被扫)"，其次"H5/其它数字人民币"。
    返回 (item or None, all_names).
    典型：ecpay_token='数字人民币子钱包支付'(被扫/子钱包，如招商银行钱包)，
         ecpay_wap='数字人民币H5支付'(网页授权)。"""
    items = []
    for it in payways or []:
        nm = str(it.get("name") or "")
        txt = str(it.get("text") or "") + str(it.get("description") or "")
        items.append((it, nm, txt))
    all_names = [nm for _, nm, _ in items]
    # 1) 显式指定名字命中
    if ecny_name:
        for it, nm, txt in items:
            if ecny_name in nm or ecny_name in txt:
                return it, all_names
    # 2) 优先子钱包/token（被扫）
    for it, nm, txt in items:
        low = (nm + txt).lower()
        if ("子钱包" in (nm + txt)) or nm == "ecpay_token" or ("token" in low and "ecpay" in low):
            return it, all_names
    # 3) 其它数字人民币（H5 等）兜底
    for it, nm, txt in items:
        low = (nm + txt).lower()
        if any(k in (nm + txt) for k in ("数字人民币", "数币")) or "ecpay" in low or "ecny" in low:
            return it, all_names
    return None, all_names


def auto_pay(*, school_pay_url: str, user: str = "", password: str = "", cookie_header: str = "",
             ecny_name: str = "数字人民币", ecny_code: str = "", phone: str = "",
             prefer_wxpay_fallback: bool = True) -> dict:
    """返回 dict: {paid, way, pay_url, qr, deeplink, ways, raw}。
    - 若有"数字人民币"支付方式且给了 ecny_code(付款码) -> 走被扫扣款
    - 否则若 prefer_wxpay_fallback -> 尝试 wxpay_wap 拿 deeplink（可推送到微信点开付款）
    """
    cp = CashierPay(cookie_header=cookie_header)
    if not cookie_header:
        if not cp.bootstrap_cas(school_pay_url, user, password):
            raise PaymentAutoError("收银台登录失败：请提供 cashier_cookie，或确认账号可在浏览器登录 cc-pay")
    c = parse_cashier_url(school_pay_url)
    referer = school_pay_url

    tr = cp.get_transaction(c, referer)
    trd = (tr.get("data") or {}) if isinstance(tr, dict) else {}
    goods_id = str(trd.get("goodsId") or "")
    if not goods_id:
        raise PaymentAutoError("读取交易失败: %s" % json.dumps(tr, ensure_ascii=False)[:200])
    money = trd.get("money")
    status = str(trd.get("status") or "")

    ways_resp = cp.get_pay_ways(c, goods_id, referer, scene="wap")
    ways = (((ways_resp.get("data") or {}).get("normal")) if isinstance(ways_resp, dict) else []) or []

    item, names = _pick_ecny(ways, ecny_name)
    if item is not None and ecny_code:
        LOG.info("使用数字人民币支付方式: %s", item.get("name"))
        r = cp.pay(c, str(item.get("id")), referer, phone=phone, ec_code=ecny_code)
        d = (r.get("data") or {}) if isinstance(r, dict) else {}
        if bool(d.get("isPaid")):
            return {"paid": True, "way": item.get("name"), "raw": r, "ways": names, "money": money}
        return {"paid": False, "way": item.get("name"), "pay_url": d.get("payUrl", ""),
                "qr": d.get("payQrCode", ""), "raw": r, "ways": names, "money": money}

    # 回退：微信 WAP deeplink（推送到手机点开付款）
    if prefer_wxpay_fallback:
        wx = next((it for it in ways if str(it.get("name")) == "wxpay_wap"), None) or \
             next((it for it in ways if "wx" in str(it.get("name")).lower()), None)
        if wx is not None:
            r = cp.pay(c, str(wx.get("id")), referer, phone=phone)
            d = (r.get("data") or {}) if isinstance(r, dict) else {}
            if bool(d.get("isPaid")):
                return {"paid": True, "way": wx.get("name"), "raw": r, "ways": names, "money": money}
            deeplink = ""
            if d.get("payUrl"):
                try:
                    html = cp.fetch_wap_page(c, d["payUrl"], referer)
                    m = re.search(r"(weixin://[^\"'<>]+)", html or "")
                    deeplink = m.group(1) if m else ""
                except Exception as e:
                    LOG.debug("wap 取 deeplink 失败: %s", e)
            return {"paid": False, "way": wx.get("name"), "pay_url": d.get("payUrl", ""),
                    "qr": d.get("payQrCode", ""), "deeplink": deeplink, "raw": r, "ways": names, "money": money}

    # 都没有：返回可用支付方式供人工/推送处理
    return {"paid": False, "way": "", "pay_url": "", "qr": "", "ways": names, "money": money,
            "error": "未找到数字人民币支付方式，可用: %s" % ",".join(names)}


def _cli():
    import argparse
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    ap = argparse.ArgumentParser(description="协议化付款(cc-pay)自检/执行")
    ap.add_argument("--school-pay-url", required=True, help="order/pay 返回的 schoolPayUrl")
    ap.add_argument("--user", default="")
    ap.add_argument("--password", default="")
    ap.add_argument("--cookie", default="", help="cc-pay 收银台 cookie（已登录时填，免 SSO）")
    ap.add_argument("--ec-code", default="", help="数字人民币付款码(被扫)")
    ap.add_argument("--payway", default="数字人民币")
    ap.add_argument("--phone", default="")
    ap.add_argument("--probe", action="store_true", help="只读：查交易/支付方式，不发起支付")
    a = ap.parse_args()
    if a.probe:
        cp = CashierPay(cookie_header=a.cookie)
        if not a.cookie:
            cp.bootstrap_cas(a.school_pay_url, a.user, a.password)
        c = parse_cashier_url(a.school_pay_url)
        tr = cp.get_transaction(c, a.school_pay_url)
        trd = (tr.get("data") or {}) if isinstance(tr, dict) else {}
        print("transaction:", json.dumps(trd, ensure_ascii=False)[:300])
        gid = str(trd.get("goodsId") or "")
        ways = cp.get_pay_ways(c, gid, a.school_pay_url).get("data", {}).get("normal", [])
        print("payways:", [(w.get("id"), w.get("name"), w.get("text")) for w in ways])
    else:
        res = auto_pay(school_pay_url=a.school_pay_url, user=a.user, password=a.password,
                       cookie_header=a.cookie, ecny_code=a.ec_code, ecny_name=a.payway, phone=a.phone)
        print(json.dumps(res, ensure_ascii=False)[:600])


if __name__ == "__main__":
    _cli()
