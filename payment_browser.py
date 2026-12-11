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
        if page.locator('#username').count() or 'sso.buaa.edu.cn' in (page.url or '') or 'CAS' in (page.title() or ''):
            try:
                page.fill('#username', user, timeout=8000)
                page.fill('#password', password, timeout=8000)
            except Exception:
                try:
                    page.fill('input[name="username"]', user, timeout=8000)
                    page.fill('input[name="password"]', password, timeout=8000)
                except Exception:
                    pass
            for sel in ['button[type="submit"]', 'input[type="submit"]', 'button:has-text("登录")', '.login-btn', '#login']:
                try:
                    if page.locator(sel).count():
                        page.locator(sel).first.click(timeout=8000)
                        break
                except Exception:
                    continue
            try:
                page.wait_for_load_state('networkidle', timeout=20000)
            except Exception:
                pass
    except Exception as e:
        LOG.debug("sso login 步骤异常: %s", e)


def direct_pay(context, school_pay_url, *, wallet_name='招商银行钱包', user='', password='',
               timeout=90000, screenshot_path=None):
    """在给定浏览器 context 里新开页面完成"直接免密支付"。返回 (ok: bool, msg: str)。"""
    page = context.new_page()
    page.set_default_timeout(timeout)
    try:
        page.goto(school_pay_url, wait_until='domcontentloaded', timeout=60000)
        _sso_login_if_needed(page, user, password)
        # 等收银台渲染
        for _ in range(30):
            if page.get_by_text('数币钱包支付').count() or page.get_by_text('应付金额').count():
                break
            page.wait_for_timeout(500)
        # 点"数币钱包支付"页签
        if not _try_click(page, ['数币钱包支付', '数币钱包'], timeout=8000):
            # 也许默认就在扫码页，尝试找 tab
            LOG.warning("未找到“数币钱包支付”页签")
        page.wait_for_timeout(600)
        # 点指定钱包
        if not _try_click(page, [wallet_name], timeout=8000):
            raise RuntimeError("未找到钱包：%s" % wallet_name)
        page.wait_for_timeout(500)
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
