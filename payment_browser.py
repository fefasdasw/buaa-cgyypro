# -*- coding: utf-8 -*-
"""收银台"直接免密支付"自动化（与你录屏一致的操作流程）。

流程：打开 schoolPayUrl → (必要时 SSO 登录) → 点页签"数币钱包支付" → 点指定钱包(如"招商银行钱包")
     → 弹窗点"确认" → 等待"支付完成"/transaction_result。
依赖你数字人民币钱包已开通"免密支付 + 绑定银行卡"，因此无需输入付款码即可直接扣款。

用法(独立测试)：
  python payment_browser.py --school-pay-url "https://cashier.cc-pay.cn/cashier?id=..&channel=BUAASSO" --wallet 招商银行钱包 --user 学号 --password 密码
"""
from __future__ import annotations

import argparse
import logging
import time

LOG = logging.getLogger('cgyy')


def _click_visible(page, name, timeout=6000):
    """点可见元素：优先 role=tab/button，其次按文本（逐个取可见的点击）。"""
    makers = [
        lambda: page.get_by_role('tab', name=name),
        lambda: page.get_by_role('button', name=name),
        lambda: page.get_by_text(name, exact=True),
        lambda: page.get_by_text(name),
    ]
    for make in makers:
        try:
            loc = make()
            n = loc.count()
        except Exception:
            continue
        for i in range(n):
            el = loc.nth(i)
            try:
                if el.is_visible():
                    el.scroll_into_view_if_needed(timeout=2000)
                    el.click(timeout=timeout)
                    return True
            except Exception:
                continue
    return False


def _try_click(page, texts, timeout=8000):
    """按可见文本依次尝试点击。"""
    for t in texts:
        try:
            loc = page.get_by_text(t, exact=True)
            if loc.count():
                loc.first.click(timeout=timeout)
                return True
        except Exception:
            pass
        try:
            loc = page.get_by_text(t).first
            if loc.count():
                loc.click(timeout=timeout)
                return True
        except Exception:
            pass
    return False


def _sso_login_if_needed(page, user, password):
    try:
        page.wait_for_load_state('domcontentloaded', timeout=15000)
    except Exception:
        pass
    filled = False
    for idsel in ['#username', 'input[name="username"]', 'input[name="j_username"]',
                  'input[placeholder*="student"]', 'input[placeholder*="学号"]', 'input[placeholder*="工号"]',
                  'input[placeholder*="ID"]']:
        try:
            loc = page.locator(idsel)
            if loc.count():
                loc.first.fill(user, timeout=5000); filled = True; break
        except Exception:
            pass
    for pwsel in ['#password', 'input[name="password"]', 'input[name="j_password"]',
                  'input[type="password"]', 'input[placeholder*="password"]', 'input[placeholder*="密码"]']:
        try:
            loc = page.locator(pwsel)
            if loc.count():
                loc.first.fill(password, timeout=5000); break
        except Exception:
            pass
    if not filled:
        return
    for bsel in ['button:has-text("Sign In")', 'button:has-text("登录")', 'button:has-text("登 录")',
                 'button[type="submit"]', 'input[type="submit"]', '.ivu-btn-primary', '.ant-btn-primary', 'text=Sign In']:
        try:
            loc = page.locator(bsel)
            if loc.count():
                loc.first.click(timeout=6000); break
        except Exception:
            pass
    try:
        page.wait_for_load_state('networkidle', timeout=25000)
    except Exception:
        pass


def direct_pay(context, school_pay_url, *, wallet_name='招商银行钱包', user='', password='',
               cookie_list=None, timeout=90000, screenshot_path=None):
    """在给定浏览器 context 里新开页面完成"直接免密支付"。返回 (ok: bool, msg: str)。"""
    # 优先：后端 SSO 登录拿收银台 cookie 注入浏览器，绕过“航财通”登录页
    if cookie_list is None and user and password:
        try:
            from payment_auto import cashier_cookie_list
            cookie_list = cashier_cookie_list(school_pay_url, user, password)
            LOG.info("后端登录取得收银台 cookie 数: %d", len(cookie_list or []))
        except Exception as e:
            LOG.warning("后端登录取 cookie 失败: %s", e)
    if cookie_list:
        try:
            context.add_cookies(cookie_list)
        except Exception as e:
            LOG.warning("注入 cookie 失败: %s", e)
    page = context.new_page()
    page.set_default_timeout(timeout)
    try:
        page.goto(school_pay_url, wait_until='domcontentloaded', timeout=60000)
        _sso_login_if_needed(page, user, password)
        # 登录后若还没到收银台，再进一次
        if not (page.get_by_text('数币钱包支付').count() or page.get_by_text('应付金额').count()):
            try:
                page.goto(school_pay_url, wait_until='domcontentloaded', timeout=60000)
            except Exception:
                pass
        # 等收银台渲染
        for _ in range(40):
            if page.get_by_text('数币钱包支付').count() or page.get_by_text('应付金额').count():
                break
            page.wait_for_timeout(500)
        # 点"数币钱包支付"页签
        try:
            page.wait_for_selector('text=数币钱包支付', timeout=15000)
        except Exception:
            pass
        clicked_tab = False
        for _ in range(10):
            if _click_visible(page, '数币钱包支付'):
                clicked_tab = True
                break
            page.wait_for_timeout(500)
        if not clicked_tab:
            LOG.warning("未找到“数币钱包支付”页签")
        page.wait_for_timeout(1200)
        # 点指定钱包
        clicked_wallet = False
        for _ in range(15):
            if _click_visible(page, wallet_name):
                clicked_wallet = True
                break
            page.wait_for_timeout(500)
        if not clicked_wallet:
            raise RuntimeError("未找到钱包：%s" % wallet_name)
        page.wait_for_timeout(800)
        # 弹窗"确认"
        ok_conf = False
        for sel in ['button:has-text("确认")', 'button:has-text("确 认")', 'text=确认']:
            try:
                if page.locator(sel).count():
                    page.locator(sel).first.click(timeout=8000); ok_conf = True; break
            except Exception:
                continue
        if not ok_conf:
            LOG.warning("未点到“确认”按钮（可能弹窗结构不同），继续等待结果")
        # 等结果
        done = False
        for _ in range(int(timeout/500)):
            try:
                if 'transaction_result' in (page.url or ''):
                    done = True; break
                if page.get_by_text('支付完成').count() or page.get_by_text('支付成功').count():
                    done = True; break
            except Exception:
                pass
            page.wait_for_timeout(500)
        if screenshot_path:
            try: page.screenshot(path=screenshot_path, full_page=True)
            except Exception: pass
        return (done, '支付完成' if done else '未检测到支付完成(超时)')
    except Exception as e:
        if screenshot_path:
            try: page.screenshot(path=screenshot_path, full_page=True)
            except Exception: pass
        return (False, repr(e))
    finally:
        try: page.close()
        except Exception: pass


def _cli():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    ap = argparse.ArgumentParser(description="收银台直接免密支付(自动化)")
    ap.add_argument("--school-pay-url", required=True)
    ap.add_argument("--wallet", default="招商银行钱包")
    ap.add_argument("--user", default="")
    ap.add_argument("--password", default="")
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=not a.headed)
        ctx = b.new_context()
        ok, msg = direct_pay(ctx, a.school_pay_url, wallet_name=a.wallet, user=a.user, password=a.password,
                             screenshot_path='pay_debug.png')
        print("RESULT:", ok, msg)
        b.close()


if __name__ == "__main__":
    _cli()
