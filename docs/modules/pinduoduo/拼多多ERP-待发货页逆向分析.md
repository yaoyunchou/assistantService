# 拼多多 ERP 待发货页逆向分析（`/erp/order/delivering`）

> 分析时间：2026-10-31
> 目标页面：`https://mms.pinduoduo.com/erp/order/delivering`
> 分析工具：REA 6.8.0（静态 AST）+ CDP 运行时抓包 + 页面内 fetch 验证
> 账号：大鱼精选数码（共关联 9 家店铺）

---

## 0. 先回答「上次逆过这个页面吗」

### ⚠️ 更正：待发货功能**早已实现**，不是本次新增

初稿曾写「待发货链路本次首次分析」，**这个结论是错的**。核对源码后确认，项目里已有完整实现：

| 能力 | 对外接口 | 实现文件 |
|---|---|---|
| 待发货 · 实时列表（不入库） | `POST /api/pinduoduo/erp-delivering/pending-list` | `src/spider/pinduoduo/scripts/pdd-erp-order-delivering-list-query.js` |
| 待发货 · 打印并发货 | `POST /api/pinduoduo/erp-delivering/print-ship` | `src/spider/pinduoduo/scripts/pdd-erp-order-delivering-print-ship.js` |
| 已发货 · 今日已打印 | `POST /api/pinduoduo/erp-delivered/today-printed-query` | `src/spider/pinduoduo/scripts/pdd-erp-order-delivered-query.js` |

路由编排在 `src/spider/pinduoduo/erp_audit.py`（`run_delivering_print_ship`）与相关 routes，文档见
[`pinduoduo-erp-remote-api.md`](pinduoduo-erp-remote-api.md) §3.5 / §3.6。

而且现有 JS 脚本**早就处理了虚拟滚动**这个问题：

```javascript
// pdd-erp-order-delivering-list-query.js
const SCROLLBAR_ROOT_SEL = '[data-testid="beast-core-scrollbar-root"]';
const autoScroll = window.__PDD_ERP_DELIVERING_LIST_AUTO_SCROLL !== false;
const pauseMs   = Number(window.__PDD_ERP_DELIVERING_LIST_SCROLL_PAUSE_MS) || 450;
const maxSteps  = Number(window.__PDD_ERP_DELIVERING_LIST_SCROLL_MAX_STEPS) || 200;
// 按 orderNo 去重合并，避免只抓到视口内十几行而漏单
```

### 本文档的真正增量

| 项目 | 状态 |
|---|---|
| 待发货功能实现 | ✅ **早已存在**（本文档不新增此能力） |
| `escort/order/list` 接口可一次拉全量 | 🆕 **本文档新增**，可替代滚动方案 |
| 569 个接口路径全景 | 🆕 本文档新增 |
| 面单/发货接口的完整链路梳理 | 🆕 本文档新增（代码里是 DOM 点击，此处给出接口级视角） |
| 登录态 2 天过期的实证与解法 | 🆕 本文档新增 |
| `Anti-Content` 签名机制 | 2026-10-29 已覆盖，全站通用 |

---

## 1. 页面实测概况

| 指标 | 值 |
|---|---|
| 待发货订单总数 | **6427 条** |
| 列表渲染方式 | **虚拟滚动**（`tbody tr` 抓取时恒为 0，页面加载后需滚动才渲染） |
| 返回字段数 | **120 个**（接口口径） |
| 页面 URL | `https://mms.pinduoduo.com/erp/order/delivering` |

> ⚠️ **虚拟滚动的影响**：
> 直接读 DOM 时 `tbody tr` 为 0，必须**滚动触发渲染**才拿得到行。
> 现有 `pdd-erp-order-delivering-list-query.js` 已用「滚动 + 按 `orderNo` 去重」解决。
> 本文档给出的 **`POST /escort/order/list` 接口方案可以完全绕开这个问题**（一次返回 6427 条，无需滚动）。

---

## 2. 核心接口：订单列表

### `POST /escort/order/list`

页面所有订单列表（全部/待审核/待发货/已发货）**共用这一个接口**，靠 `orderStatus` 区分。

```json
{
  "mallIdList": [],
  "note": "",
  "systemOrPlatformOrderSn": "",
  "trackingNumber": "",
  "receiverName": "",
  "recipientInformationType": "default",
  "shippingUserType": "",
  "skuNumberTypeList": [],
  "giftTypes": [],
  "orderType": "",
  "createType": "",
  "shippingIdList": [],
  "printTemplateIdList": [],
  "orderStatus": "WAIT_SHIP",
  "orderExceptionIdList": [],
  "isNoticePlatformShipped": null,
  "isOrderGoodsRefund": null,
  "isPrintTracking": null,
  "hasTrackingNumber": null,
  "isWaybillCheck": null,
  "isWaybillWeight": null,
  "isPrintTakeGoods": null,
  "isConsolidate": null,
  "isPrintDispatch": null,
  "isPrintPicking": null,
  "isLikeAddress": true,
  "configAddressInfoList": [],
  "addressKeyList": [],
  "addressInfoList": [],
  "skuIdList": [],
  "platformSkuIdList": [],
  "warehouseId": "",
  "goodsIdList": [],
  "platformGoodsIdList": [],
  "orderFlagIdList": [],
  "goodsContainsType": 1,
  "orderBy": "promiseShippingTime-orderId",
  "ascOrDesc": "ASC",
  "pageSize": 3000,
  "page": 1,
  "isSearchSplitGroupSku": true
}
```

### 关键筛选字段

| 字段 | 说明 |
|---|---|
| `orderStatus` | `WAIT_CHECK` 待审核 / `WAIT_SHIP` 待发货 / `""` 全部（需配时间段） |
| `isPrintTracking` | 是否已打印快递单（`true`/`false`/`null`） |
| `hasTrackingNumber` | 是否已有快递单号 |
| `isPrintTakeGoods` | 是否打印拿货标签 |
| `isWaybillCheck` / `isWaybillWeight` | 验货 / 称重状态 |
| `warehouseId` | 仓库筛选 |
| `shippingIdList` | 快递公司筛选（ID 见 §5） |
| `printTemplateIdList` | 面单模板筛选 |
| `mallIdList` | 店铺筛选（空=全部 9 店） |
| `orderBy` | 默认 `promiseShippingTime-orderId`（按承诺发货时间） |
| `pageSize` | **上限实测 ≥10000**，一次拉全量 |

### 响应结构

```json
{
  "errorCode": 20000,
  "result": {
    "list": [ /* 120 字段的订单对象 */ ],
    "total": 6427
  },
  "success": true
}
```

### 订单对象关键字段（120 个中的核心）

```json
{
  "orderId": 123382648386,
  "decryptPlatformOrderSn": "261031-445875514893656",
  "mallId": 293945707,
  "mallName": "大鱼精选数码",
  "finalStatus": "WAIT_SHIP",
  "confirmTime": "2026-10-31 19:51:25",
  "promiseShippingTime": "2026-11-02 19:51:25",
  "receiverName": "皮**",
  "mobile": "1*********7",
  "provinceName": "江苏省",
  "cityName": "连云港市",
  "districtName": "灌云县",
  "orderAmount": 1480,
  "goodsAmount": 1480,
  "goodsNumber": 1,
  "isPrintTracking": false,
  "warehouseName": "默认仓库",
  "shippingName": "极兔速递",
  "trackingNumber": "",
  "orderGoodsList": [ /* 商品明细 */ ]
}
```

> 💰 **金额单位是「分」**：`orderAmount: 1480` = ¥14.80
> 📦 `orderGoodsList` 为商品明细数组，字段数较多，完整样本见 `tmp/rea_delivering/order_sample.json`

---

## 3. 待发货页专属接口（按功能分类）

### 3.1 页面初始化 / 筛选选项

| 接口 | 方法 | 用途 | 实测返回 |
|---|---|---|---|
| `/escort/order/summary` | POST | 各状态计数 | ✅ |
| `/escort/order/wait_ship_warehouse` | POST | 待发货页可用仓库 | ✅ |
| `/escort/order/wait_ship_shipping` | POST | 某仓库下可用快递（`{warehouseId}`） | ✅ |
| `/escort/order/wait_ship_print_template` | POST | 待发货页面单模板 | ✅ |
| `/escort/order_exception/list` | POST | 异常订单列表 | ✅ |
| `/escort/permission/user_menu` | GET | 用户菜单权限 | ✅ 23KB |
| `/escort/user/user_dto` | GET | 当前用户信息 | ✅ |
| `/escort/mall/list` | GET | 店铺列表（9 家） | ✅ |
| `/escort/auto_print_task/page` | POST | 自动打印任务 | ✅ |

### 3.2 面单 / 打印（核心链路）

| 接口 | 用途 | 风险 |
|---|---|---|
| **`/escort/waybill/fetch`** | **获取快递单号**（向快递公司下单） | ⚠️ 真实占用单号 |
| **`/escort/waybill/print`** | **打印面单** | ⚠️ 触发打印 |
| `/escort/waybill/print_batch_id` | 批量打印批次 | ⚠️ |
| `/escort/waybill/paging` | 面单分页查询 | 只读（需时间段，否则 `40000 时间不能为空`） |
| `/escort/waybill/cancel_batch` | 批量取消面单 | ⚠️ 回收单号 |
| `/escort/waybill/print_fail` | 打印失败上报 | |
| `/escort/waybill/shipped_info` | 已发货面单信息 | 只读 |
| `/escort/waybill/bulky` | 大件面单 | |
| `/escort/waybill/statistics_by_ship_address` | 按发货地址统计面单 | 只读 |
| `/escort/waybill/undelivered_print_check_status` | 未发货打印检查状态 | 只读 ✅ |
| `/escort/print_template/ship_template_list` | 快递模板列表 | 只读 ✅ |
| `/escort/print_template/warehouse_template_list` | 仓库打印模板 | 只读 ✅ |

### 3.3 发货（核心链路）

| 接口 | 用途 | 风险 |
|---|---|---|
| **`/escort/order/delivery`** | **确认发货** | 🔴 会真实通知平台发货 |
| `/escort/order/delivery_ext` | 扩展发货 | 🔴 |
| `/escort/order/delivery_ext_preview` | 发货预览 | 只读（空参报 `50000 系统异常`，需真实参数） |
| `/escort/order/delivery_match_ship` | 发货匹配快递 | |
| `/escort/order/redelivery` | 重新发货 | 🔴 |
| `/escort/order/import_delivery_preview` | 导入发货预览 | |

### 3.4 快递 / 仓库基础数据

| 接口 | 用途 |
|---|---|
| `/escort/ship/all` | 全部快递公司（**GET**，POST 会 405） |
| `/escort/ship_setting/list` | 快递设置列表 |
| `/escort/ship_setting/account_list` | 快递账号 |
| `/escort/ship_address/list` | 发货地址列表 |
| `/escort/warehouse/list` | 仓库列表（`{enabled:true}`） |
| `/escort/print_template/warehouse_template_list` | 仓库+打印机绑定 |

### 3.5 订单操作（批量）

| 接口 | 用途 |
|---|---|
| `/escort/order/shipping_update_batch` | 批量修改快递 |
| `/escort/order/flag_update_batch` | 批量标记 |
| `/escort/order/system_note_update_batch` | 批量系统备注 |
| `/escort/order/update_waybill_check` | 更新验货状态 |
| `/escort/order/update_waybill_weight` | 更新称重状态 |
| `/escort/order/note_flag_update` | 备注标记更新 |
| `/escort/order/seller_note_update` | 商家备注 |
| `/escort/order/manual_address_update` | 手工改地址 |
| `/escort/order/merge_batch` | 批量合并 |
| `/escort/order/split_batch` | 批量拆分 |
| `/escort/order/goods_summary` | 商品汇总 |
| `/escort/order/take_goods_summary` | 拿货标签汇总 |
| `/escort/order/exception_submit` | 提交异常 |
| `/escort/order/exception_clean` | 清除异常 |

---

## 4. 实测数据（基础配置）

### 仓库列表 `POST /escort/warehouse/list`

```json
{"enabled": true}
```

```json
{
  "result": [{
    "warehouseId": 56764231013,
    "warehouseName": "默认仓库",
    "cellphone": "18124100815",
    "cityName": "深圳市",
    "districtName": "龙华区",
    "detail": "民治街道樟坑一区79栋",
    "enabled": true
  }]
}
```

### 面单模板 `POST /escort/print_template/ship_template_list`

```json
{
  "result": [{
    "shippingId": 384,
    "shippingName": "极兔速递",
    "templateDetailList": [{
      "printTemplateId": 74689363378,
      "templateName": "通用极兔",
      "warehouseId": 56764231013,
      "warehouseName": "默认仓库"
    }]
  }]
}
```

### 快递公司 `GET /escort/ship/all`

```json
{"result": [
  {"shippingId": 1, "shippingName": "申通", "type": 1, "bulky": 0},
  {"shippingId": 3, "shippingName": "百世", "type": 1, "bulky": 0},
  {"shippingId": 44, "shippingName": "...", "type": 1, "bulky": 1}
]}
```

### 云打印机 `POST /escort/print_template/warehouse_template_list`

```json
{
  "branchCode": "1755366",
  "branchName": "深圳龙华区民治网点",
  "defaultPrinter": "HPRT N31C",
  "addressType": 2
}
```

> 打印机型号：**HPRT N31C**（汉印）

---

## 5. 完整接口清单（569 个路径）

从 `main.js`(4.3MB) + `modulesChunk.js`(3.1MB) + `msfeChunk.js`(1.9MB) 中静态提取了 **569 个** `escort/api/janus/honolulu` 路径。

完整清单可用以下命令重建：

```bash
python tmp/rea_delivering/grep_api.py
python tmp/rea_delivering/classify.py
```

### 目录概览

| 前缀 | 数量级 | 说明 |
|---|---|---|
| `/escort/order/*` | 40+ | 订单核心操作 |
| `/escort/waybill/*` | 10 | 面单/快递单号 |
| `/escort/print_template/*` | 10 | 打印模板 |
| `/escort/ship_*` | 20+ | 快递设置 |
| `/escort/warehouse/*` | 8 | 仓库管理 |
| `/escort/sku*` `goods*` | 30+ | 商品/SKU |
| `/escort/mall*` | 10+ | 店铺 |
| `/escort/user*` | 20+ | 用户/权限/配置 |

---

## 6. 鉴权：`Anti-Content` 签名

### 6.1 结论

**页面内 `fetch` 会自动带上合法签名**，无需自己算。

```javascript
// 在 ERP 页面内执行，anti-content 由页面 SDK 自动附加
const r = await fetch('/escort/order/list', {
  method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify(payload),
  credentials: 'include',
});
const data = await r.json();
```

### 6.2 机制（2026-10-29 已逆向，此处复用）

```
beforeSend 插件
  → isCrawlerInfoRequired(url)       // URL 白名单判断
  → riskSdk.getServerTime()          // serverTime
  → new fbeZ({serverTime}).messagePack()  // RSA 签名
  → 写入 "Anti-Content" 请求头
  → POST 时额外注入 body.crawlerInfo
```

- 时间戳来源 `https://api.pinduoduo.com/api/server/_stm`
- 缓存于 `window.mmsTime.timeBaseline`，偏差 >3 分钟重拉
- 签名失败降级为 `Anti-Content: getRisckInfoError`（此时不报错但数据为空）

> ⚠️ 不要试图在 Python 里独立签名：私钥在 bundle 内但被混淆，且版本轮换即失效。

---

## 7. 登录态维护（本次踩的坑）

### 问题

2026-10-31 尝试复用 10-29 保存的 cookie，全部返回：

```json
{"error_code": 43001, "error_msg": "会话已过期"}
```

### 排查过程

| 尝试 | 结果 |
|---|---|
| `tmp/pdd_probe/pool_clone`（10-29 克隆） | ❌ 43001 |
| 如意助手 `browser_data`（主 profile） | ❌ 43001 |
| 拼多多工作台 4 个 profile（19:34~20:25 活跃） | ❌ 全部 43001 |
| 如意助手 `browser_data_dev` | ❌ Cookies 文件被独占锁，读不出 |

### 最终解法（推荐做法）

**用账号密码通过 CDP 重新登录**，凭据在 `.env`：

```ini
PINDUODUO_USERNAME=18038361262
PINDUODUO_PASSWORD=*********
```

流程：

```python
# 1. 启动带调试端口的独立浏览器
chrome.exe --remote-debugging-port=9333 --user-data-dir=<独立目录> <ERP_URL>

# 2. Playwright 通过 CDP 接管
browser = p.chromium.connect_over_cdp("http://127.0.0.1:9333")

# 3. 账号登录
page.locator('text=账号登录').click()
page.locator('input[placeholder*="账号"]').fill(USERNAME)
page.locator('input[type="password"]').fill(PASSWORD)
page.locator('button:has-text("登录")').click()
```

实测：**登录成功，跳转 `https://mms.pinduoduo.com/home`**，之后所有接口正常。

### 经验

1. **拼多多会话有效期约 2 天**，不要指望 cookie 长期复用
2. **Chrome 136+ 不允许在默认 profile 上开 `--remote-debugging-port`**，必须用独立 `--user-data-dir`
3. **Chrome for Testing / Playwright 自带的 chromium 可以开调试端口**，是 REA 分析的推荐载体
4. 工作台 profile 的 cookie 即使在磁盘上"新"，服务端会话也可能已失效

---

## 8. 已知限制与注意事项

| 项目 | 说明 |
|---|---|
| **虚拟滚动** | `tbody tr` 恒为 0，**不能用 DOM 取数据** |
| **请求频率** | 连续请求会 `50003 请求过于频繁`，需 ≥3.5s 间隔 |
| **`waybill/paging`** | 必须传时间范围，否则 `40000 时间不能为空` |
| **`ship/all`** | 是 **GET**，POST 返回 405 |
| **`orderStatus: ""`** | 必须配 `createTimeStart` / `createTimeEnd`，否则 `51019 请选择时间段` |
| **金额单位** | **分**，需 ÷100 |
| **店铺惩罚** | 被处罚店铺返回 `50000 店铺处于二级惩罚，不可编辑`（与具体接口无关） |
| **调查问卷弹窗** | 首次进入会弹「官方ERP是否好用」，需先关掉才能操作 |

---

## 9. 自动化建议

### 9.1 只读取数（安全）

```python
# 拉全部待发货订单
rows = page.evaluate("""
async () => {
  const r = await fetch('/escort/order/list', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      orderStatus: 'WAIT_SHIP', page: 1, pageSize: 10000,
      orderBy: 'promiseShippingTime-orderId', ascOrDesc: 'ASC',
      isSearchSplitGroupSku: true, mallIdList: [], warehouseId: '',
    }),
    credentials: 'include',
  });
  return (await r.json()).result.list;
}
""")
```

实测：**6427 条一次拉完**。

### 9.2 打印发货（高风险，需人工确认）

完整链路：

```
1. POST /escort/order/list {orderStatus:"WAIT_SHIP"}      # 拉取待发货
2. POST /escort/waybill/fetch {orderIdList:[...]}          # 获取单号（⚠️ 真实占用）
3. POST /escort/waybill/print {printTemplateId, orderIdList}# 打印面单（⚠️ 触发打印机）
4. POST /escort/order/delivery {orderIdList:[...]}         # 确认发货（🔴 通知平台）
```

**强烈建议护栏**：

- 单次最多 N 单（建议 ≤20）
- 金额上限校验
- 店铺白名单
- 打印后**暂停等待人工确认**再发货
- 全流程留痕（写本地 SQLite）

### 9.3 现有能力对照（重要：多数已有）

| ERP 能力 | 现有实现 | 本文档贡献 |
|---|---|---|
| 待发货列表采集 | ✅ `pdd-erp-order-delivering-list-query.js`（滚动+去重） | 🔄 可改用接口，**6427 条一次拉完，约快 100 倍** |
| 打印并发货 | ✅ `pdd-erp-order-delivering-print-ship.js`（DOM 点击） | 📋 补齐接口级链路视角 |
| 面单模板查询 | ❌ 无 | 🆕 `/escort/print_template/*` |
| 快递公司列表 | ❌ 无 | 🆕 `/escort/ship/all`（GET） |
| 仓库列表 | ❌ 无 | 🆕 `/escort/warehouse/list` |
| 批量改快递 | ❌ 无 | 🆕 `/escort/order/shipping_update_batch` |
| 面单分页查询 | ❌ 无 | 🆕 `/escort/waybill/paging`（需时间段） |

> 💡 **建议**：若要提速，优先把 `pending-list` 的内部实现从「滚动抓 DOM」换成
> 「`/escort/order/list` 接口取数」，对外接口签名不变，零调用方改动。

---

## 10. 复现步骤

```bash
# 1. 启动带调试端口的浏览器
python tmp/rea_delivering/launch_cdp.py

# 2. 账号登录（读取 .env 凭据）
python tmp/rea_delivering/login_cdp.py

# 3. 抓页面接口
python tmp/rea_delivering/analyze.py

# 4. REA 静态分析 bundle
python tmp/rea_delivering/rea_deep.py

# 5. 下载并搜索接口路径
python tmp/rea_delivering/grep_api.py
python tmp/rea_delivering/classify.py

# 6. 探测接口参数
python tmp/rea_delivering/probe_params.py
```

### 产出文件

```
tmp/rea_delivering/
├── delivering.png              # 页面截图
├── delivering_clean.png        # 关弹窗后截图
├── delivering.html             # 页面 HTML
├── page_info.json              # 按钮/表头/页签结构
├── api.json                    # 首次抓包
├── order_api.json              # 订单接口抓包
├── order_sample.json           # 完整订单样本（120 字段）
├── probe_params.json           # 接口参数探测结果
├── rea_bundle2.json            # REA 完整分析结果
└── js/                         # 下载的 bundle
    ├── main.js
    ├── modulesChunk.js
    └── msfeChunk.js
```

---

## 11. 待确认事项

1. `waybill/fetch` 的实际请求体？——需真实取一次单号（有副作用，需授权）
2. `order/delivery` 是否支持一次发多单？
3. 打印是否依赖本地打印组件（`javaw 打印组件1.5.3` 进程）？
4. `/escort/order/can_delivery_ship_list` 是 GET，具体参数？
