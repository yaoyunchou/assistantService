# -*- coding: utf-8 -*-
"""验证：在 ERP 页面内用 fetch 拉全量订单，对比 DOM 滚动方案。

核心验证点：
1. 页面内 fetch 能否通过 anti-content 校验
2. pageSize=3000 是否真的能一次拉全
3. 耗时对比

只读，不写任何数据。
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
OUT.mkdir(parents=True, exist_ok=True)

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
    status: resp.status,
    ms: Math.round(ms),
    ok: !!data,
    errorCode: data && data.errorCode,
    errorMsg: data && data.errorMsg,
    count: data && data.result && (data.result.list || []).length,
    total: data && data.result && data.result.total,
    sample: (data && data.result && data.result.list || []).slice(0, 2),
    rawHead: text.slice(0, 300),
  };
}
"""


def main() -> None:
    cookies = ck.get_playwright_cookies(user_data_dir=POOL_PROFILE, profile="Default")
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    clone = ROOT / "tmp" / "verify" / "profile"
    shutil.rmtree(clone, ignore_errors=True)
    shutil.copytree(POOL_PROFILE, clone, ignore=shutil.ignore_patterns("GrShaderCache", "ShaderCache", "*Cache*"))

    results = {}

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(clone), headless=False, no_viewport=True, executable_path=exe,
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
            locale="zh-CN", timezone_id="Asia/Shanghai",
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox",
                  "--disable-web-security", "--disable-site-isolation-trials", "--start-maximized"],
        )
        ctx.add_cookies(cookies)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        # 先进入 ERP 页面，让 SDK 加载
        print("[1] 打开待审核页，等待 SDK 就绪...")
        page.goto("https://mms.pinduoduo.com/erp/order/audit", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(9000)
        print("    URL:", page.url)

        # 确认页面 API 客户端存在
        has_api = page.evaluate("() => typeof window.fetch === 'function'")
        print("    window.fetch:", has_api)

        # 基线：先测现有 DOM 行数
        dom_rows = page.locator("tbody tr").count()
        print(f"    DOM 行数（待审核）: {dom_rows}")

        # 测试 1: 待审核（WAIT_CHECK）
        print("\n[2] fetch 测试：待审核")
        payload_wait_check = {
            "mallIdList": [], "note": "", "systemOrPlatformOrderSn": "", "trackingNumber": "",
            "receiverName": "", "recipientInformationType": "default", "shippingUserType": "",
            "skuNumberTypeList": [], "giftTypes": [], "orderType": "", "createType": "",
            "shippingIdList": [], "printTemplateIdList": [], "orderStatus": "WAIT_CHECK",
            "orderExceptionIdList": [], "isNoticePlatformShipped": None, "isOrderGoodsRefund": None,
            "isPrintTracking": None, "hasTrackingNumber": None, "isWaybillCheck": None,
            "isWaybillWeight": None, "isPrintTakeGoods": None, "isConsolidate": None,
            "isPrintDispatch": None, "isPrintPicking": None, "isLikeAddress": True,
            "configAddressInfoList": [], "addressKeyList": [], "addressInfoList": [],
            "skuIdList": [], "platformSkuIdList": [], "warehouseId": "", "goodsIdList": [],
            "platformGoodsIdList": [], "orderFlagIdList": [], "goodsContainsType": 1,
            "orderBy": "promiseShippingTime-orderId", "ascOrDesc": "ASC",
            "pageSize": 3000, "page": 1, "isSearchSplitGroupSku": True,
        }
        r1 = page.evaluate(FETCH_JS, payload_wait_check)
        print(f"    status={r1['status']} ms={r1['ms']} count={r1['count']} total={r1['total']}")
        print(f"    errorCode={r1['errorCode']} errorMsg={r1['errorMsg']}")
        results["wait_check"] = r1

        # 测试 2: 全部订单（orderStatus 空）
        print("\n[3] fetch 测试：全部订单 pageSize=3000")
        payload_all = dict(payload_wait_check)
        payload_all["orderStatus"] = ""
        r2 = page.evaluate(FETCH_JS, payload_all)
        print(f"    status={r2['status']} ms={r2['ms']} count={r2['count']} total={r2['total']}")
        print(f"    errorCode={r2['errorCode']} errorMsg={r2['errorMsg']}")
        results["all"] = r2

        # 测试 3: 待发货
        print("\n[4] fetch 测试：待发货")
        payload_ship = dict(payload_wait_check)
        payload_ship["orderStatus"] = "WAIT_SHIP"
        r3 = page.evaluate(FETCH_JS, payload_ship)
        print(f"    status={r3['status']} ms={r3['ms']} count={r3['count']} total={r3['total']}")
        results["wait_ship"] = r3

        # 测试 4: 翻页能力（page=2）
        print("\n[5] fetch 测试：分页 page=2")
        payload_p2 = dict(payload_all)
        payload_p2["page"] = 2
        r4 = page.evaluate(FETCH_JS, payload_p2)
        print(f"    status={r4['status']} ms={r4['ms']} count={r4['count']}")

        # 测试 5: pageSize 上限探测
        print("\n[6] fetch 测试：pageSize=10000 上限探测")
        payload_big = dict(payload_all)
        payload_big["pageSize"] = 10000
        r5 = page.evaluate(FETCH_JS, payload_big)
        print(f"    status={r5['status']} ms={r5['ms']} count={r5['count']} total={r5['total']}")

        (OUT / "fetch_result.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # 打印待审核样本字段
        if r1["sample"]:
            print("\n=== 待审核订单字段样本 ===")
            s = r1["sample"][0]
            keys = ["orderId", "decryptPlatformOrderSn", "mallName", "finalStatus",
                    "confirmTime", "promiseShippingTime", "receiverName", "mobile",
                    "provinceName", "cityName", "districtName", "orderAmount",
                    "goodsAmount", "goodsNumber", "isPrintTracking"]
            for k in keys:
                print(f"    {k}: {s.get(k)}")
            print(f"    orderGoodsList: {len(s.get('orderGoodsList') or [])} 条")

        print("\nsaved:", OUT / "fetch_result.json")
        ctx.close()


if __name__ == "__main__":
    main()
