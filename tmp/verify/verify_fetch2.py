# -*- coding: utf-8 -*-
"""补齐验证：
1. 全部订单必须带时间段（51019 报错）
2. 分页 page=2 为何返回空（可能 pageSize 过大导致越界）
3. 待发货 3000 条 + 分页拉完 6382 条的总耗时
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "verify"

FETCH_JS = r"""
async (payload) => {
  const t0 = performance.now();
  const resp = await fetch('/escort/order/list', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    credentials: 'include',
  });
  const ms = performance.now() - t0;
  const text = await resp.text();
  let data = null;
  try { data = JSON.parse(text); } catch (e) {}
  return {
    status: resp.status, ms: Math.round(ms),
    errorCode: data && data.errorCode, errorMsg: data && data.errorMsg,
    count: ((data && data.result && data.result.list) || []).length,
    total: data && data.result && data.result.total,
    firstOrderId: ((data && data.result && data.result.list) || [])[0]?.orderId,
    lastOrderId: ((data && data.result && data.result.list) || []).slice(-1)[0]?.orderId,
  };
}
"""

BASE = {
    "mallIdList": [], "note": "", "systemOrPlatformOrderSn": "", "trackingNumber": "",
    "receiverName": "", "recipientInformationType": "default", "shippingUserType": "",
    "skuNumberTypeList": [], "giftTypes": [], "orderType": "", "createType": "",
    "shippingIdList": [], "printTemplateIdList": [], "orderExceptionIdList": [],
    "isNoticePlatformShipped": None, "isOrderGoodsRefund": None, "isPrintTracking": None,
    "hasTrackingNumber": None, "isWaybillCheck": None, "isWaybillWeight": None,
    "isPrintTakeGoods": None, "isConsolidate": None, "isPrintDispatch": None,
    "isPrintPicking": None, "isLikeAddress": True, "configAddressInfoList": [],
    "addressKeyList": [], "addressInfoList": [], "skuIdList": [], "platformSkuIdList": [],
    "warehouseId": "", "goodsIdList": [], "platformGoodsIdList": [], "orderFlagIdList": [],
    "goodsContainsType": 1, "orderBy": "promiseShippingTime-orderId", "ascOrDesc": "ASC",
    "isSearchSplitGroupSku": True,
}


def main() -> None:
    # 直接复用已成功克隆的 profile（避免与运行中的如意助手抢文件锁）
    clone = ROOT / "tmp" / "pdd_probe" / "pool_clone"
    print("profile:", clone, "cookies exists:", (clone / "Default" / "Network" / "Cookies").exists())
    cookies = []

    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    print("exe:", exe)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(clone), headless=False, no_viewport=True, executable_path=exe,
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
            locale="zh-CN", timezone_id="Asia/Shanghai",
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox",
                  "--disable-web-security", "--disable-site-isolation-trials", "--start-maximized"],
        )
        ctx.add_cookies(cookies) if cookies else None
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://mms.pinduoduo.com/erp/order/audit", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(9000)

        # A. 全部订单 + 时间段
        print("=== A. 全部订单（带时间段）===")
        p_all = dict(BASE, orderStatus="", pageSize=3000, page=1,
                     createTimeStart="2026-07-01 00:00:00", createTimeEnd="2026-10-29 23:59:59")
        r = page.evaluate(FETCH_JS, p_all)
        print(f"  status={r['status']} ms={r['ms']} count={r['count']} total={r['total']} err={r['errorCode']} {r['errorMsg']}")

        # B. 分页问题：pageSize=1000 走 page=2
        print("\n=== B. 分页 pageSize=1000 page=1/2/3 ===")
        for pg in (1, 2, 3):
            pp = dict(BASE, orderStatus="WAIT_SHIP", pageSize=1000, page=pg)
            rr = page.evaluate(FETCH_JS, pp)
            print(f"  page={pg}: count={rr['count']} total={rr['total']} ms={rr['ms']} "
                  f"first={rr['firstOrderId']} last={rr['lastOrderId']}")

        # C. 用 pageSize=3000 拉完 6382 条
        print("\n=== C. 待发货分页拉全量 ===")
        all_orders, pg, t0 = [], 1, time.time()
        while True:
            pp = dict(BASE, orderStatus="WAIT_SHIP", pageSize=3000, page=pg)
            rr = page.evaluate(FETCH_JS, pp)
            print(f"  page={pg}: count={rr['count']} total={rr['total']} ms={rr['ms']}")
            if not rr["count"]:
                break
            all_orders.extend(range(rr["count"]))  # 只计数
            if len(all_orders) >= (rr["total"] or 0):
                break
            pg += 1
            if pg > 5:
                break
        print(f"  总耗时 {time.time() - t0:.1f}s, 累计 {len(all_orders)} 条")

        # D. PageSize 极限
        print("\n=== D. pageSize 极限探测 ===")
        for size in (3000, 5000, 10000):
            pp = dict(BASE, orderStatus="WAIT_SHIP", pageSize=size, page=1)
            rr = page.evaluate(FETCH_JS, pp)
            print(f"  pageSize={size}: count={rr['count']} total={rr['total']} ms={rr['ms']} err={rr['errorMsg']}")

        ctx.close()


if __name__ == "__main__":
    main()
