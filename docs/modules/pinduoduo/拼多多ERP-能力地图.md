# 拼多多官方 ERP 能力地图（实测）

> 采集时间：2026-10-29 12:00–12:20
> 采集方式：复用拼多多工作台登录态 cookie → Playwright（Chromium 1217）真实登录
> 账号：**大鱼精选数码**（主账号），共关联 **9 家店铺**
> 目标域：`https://mms.pinduoduo.com/erp/`

---

## 0. 一句话结论

拼多多官方 ERP 是一个**跨店铺的订单中台**：把 9 家店铺的订单/售后/库存/采购聚合到一处，
提供「审核 → 打单 → 发货」的主流水线，加上库存同步、利润报表、快递对账等经营能力。

**对自动化的关键判断**：接口有 `anti-content` 动态风控签名，**纯 HTTP 直连不可行**，
必须走「真实浏览器 + 页面内点击」或「页面内 fetch（复用页面自身的签名能力）」。

---

## 1. 模块全图（8 个一级模块 / 40+ 子功能）

### 1.1 订单（核心）

| 子菜单 | 功能 | 页面路径 |
|---|---|---|
| 新手引导 | 引导流程 | - |
| **订单全流程** | 订单全生命周期视图 | - |
| **订单管理** | 主列表（全部/待审核/待发货/已发货/异常/已关闭/预售/售后/快递拦截/扫描发货/物流预警） | `/erp/order/all` |
| 订单管理（二级） | 同上，另一入口 | `/erp/order/delivering` 等 |
| **物流预警** | 揽收超时预警 | - |
| **导入发货** | 批量 Excel 导入发货 | - |
| 扫描验货 | 扫码枪验货 | - |
| 扫描称重 | 扫码称重 | - |
| 扫描发货 | 扫码发货 | - |
| **打印发货** | 打单+发货主流程 | `/erp/order/delivering` |
| 订单打印 | 打印面单 | - |
| 后置打印 | 发货后补打 | - |
| 拿货标签 | 拣货标签 | - |
| 打印相关 | 分组标题 | - |
| 面单查询/回收 | 面单号管理 | - |
| 面单统计 | 面单用量统计 | - |
| 打印日志 | 打印审计 | - |

**订单页签实测数据量**（2026-10-29 12:12）：

| 页签 | 路径 | 条数 |
|---|---|---|
| 全部订单 | `/erp/order/all` | **78** |
| 待审核 | `/erp/order/audit` | **1** |
| 待发货 | `/erp/order/delivering` | **12** |
| 已发货 | `/erp/order/delivered` | **61** |
| 预售订单 | `/erp/order/presell` | 0 |
| 售后管理 | `/erp/after-sale/manage` | **21** |

### 1.2 售后

| 子菜单 | 功能 |
|---|---|
| 售后全流程 | 售后生命周期视图 |
| 售后管理 | 售后单列表 `/erp/after-sale/manage` |
| 售后单处理 | 待处理售后 |
| 快递拦截 | 拦截在途快递 |
| 售后扫描登记 | 退货扫码入库 |
| 售后扫描记录 | 登记记录 |

**售后页可执行动作**：同意退款 / 同意拒收退款 / 同意退货 / 同意补寄 / 同意换货 / 确认收货 / 批量修改收货仓 / 创建售后单 / 修改标记备注

### 1.3 采购

| 子菜单 | 功能 |
|---|---|
| 客户管理 | 客户档案 |
| 供应商管理 | 供应商档案 |
| 采购管理 | 采购单总览 |
| 采购单管理 | 采购单 CRUD |
| 采购退货单 | 退货给供应商 |
| **采购建议** | 依据销量/库存生成补货建议 |

### 1.4 库存

| 子菜单 | 功能 |
|---|---|
| 库存查看 | 库存总览 |
| 库存状况 | SKU 维度库存 |
| 库存操作 | 手工调整 |
| 其它入库处理 | 非采购入库 |
| 其它出库处理 | 非销售出库 |
| 调拨单 | 跨仓调拨 |
| 盘点单 | 库存盘点 |
| **库存同步设置** | 多店铺库存同步规则（本项目 `isInventorySync: true` 已开） |

### 1.5 报表

| 子菜单 | 功能 |
|---|---|
| 订单统计 | 订单维度汇总 |
| 订单商品统计 | SKU 维度汇总 |
| 商品库存 | 库存报表 |
| **进销存报表** | 采购/销售/库存三表联动 |
| **利润报表** | 毛利核算（经营概况 / 利润报表 / 基础设置 / 成本费用设置 / 导入货款账单） |
| 快递对账 | 运费对账 |

### 1.6 商品

| 子菜单 | 功能 |
|---|---|
| 商品管理 | 分组标题 |
| ERP商品资料 | ERP 主档商品 |
| ERP组合商品 | 组合/套装 |
| 店铺商品管理 | 各店铺在售商品 |
| 商品绑定关系 | 平台 SKU ↔ ERP SKU 映射 |
| 商品工具 | 批量工具 |
| ERP随机发货商品 | 随机发货池 |

### 1.7 设置

| 分类 | 子菜单 |
|---|---|
| 基础设置 | 店铺设置 / 仓库设置 / 子账号设置 / 发货地址管理 / 常用联系人 |
| 快递&打印设置 | 快递模板设置 / 其它打印模板设置 / 面单共享 / 运费模版设置 / 云打印机设置 |
| 系统配置 | 订单策略 / 基础设置（系统） / 对接云仓设置 |

### 1.8 教程

无子菜单，跳转官方教程。

---

## 2. 首页待办看板（自动化调度依据）

首页 `/erp/home` 暴露 6 个实时计数，是**最省成本的任务触发器**：

| 指标 | 实测值 | 自动化含义 |
|---|---|---|
| 待审核 | 1 件 | >0 才需要跑审核流程 |
| 待发货 | 12 件 | >0 才需要打单发货 |
| 即将延迟发货 | 4 件 | **高危**，需优先处理 |
| 未打印 | 12 件 | 打单前置 |
| 异常订单 | 0 件 | >0 需人工介入 |
| 物流预警 / 物流异常 | 1 / 0 | 揽收超时 |

数据接口：`POST /escort/order/summary`（返回各状态计数）
另有 `POST /escort/order/exception_summary`（异常订单摘要）

---

## 3. 订单审核：完整交互链路（已实测）

### 3.1 页面结构

- URL：`https://mms.pinduoduo.com/erp/order/audit`
- 表格行容器：`tbody tr`，class `TB_tr_5-184-0`
- **复选框**：原生 `<input type="checkbox">` 包在 `<label data-testid="beast-core-checkbox">` 里
  - ⚠️ 直接 `input.check()` 会报 `Element is outside of the viewport`
  - ✅ **必须点 `label`**：`page.locator('tbody tr').first.locator('label').first.click()`
  - 勾选成功后页面文案变为 `本页已选1条记录`
- 全选控件：`全选 / 反选` 文字链接

### 3.2 审核按钮

```
button:has-text("审核")
```

按钮 class：`BTN_outerWrapper_5-184-0 BTN_primary_5-184-0 ...`
父容器：`sc-cRmpXP hiTyMi btn-primary`

**注意**：「审核」是**分裂按钮（split button）**——文字按钮 + 右侧无文字的箭头按钮（同一父容器）。
文字按钮 = 直接提交审核；箭头 = 下拉更多审核选项。

### 3.3 提交接口（实测抓包）

```
POST https://mms.pinduoduo.com/escort/order/check_confirm/normal
Body: {"orderIdList":[122694236991]}
```

- **无二次确认弹窗**：点「审核」即发请求，`has dialog: 0`
- 成功判定：该订单从待审核列表消失、`待审核(N)` 计数 -1
- 相关接口命名规律：`check_confirm/normal`（普通审核），推测还有 `check_confirm/xxx` 变体

### 3.4 其它订单动作接口（从按钮反推）

| 按钮 | 推测接口 |
|---|---|
| 打回审核 | `check_confirm/reject` 或 `order/reject_check` |
| 提交异常 | `order_exception/submit` |
| 清除异常 | `order_exception/clear` |
| 关闭订单 | `order/close` |
| 设置快递 | `order/set_express` |
| 合并订单 | `order/merge` |
| 订单拆分 | `order/split` |

> 均未实测，接入前需抓包确认。

---

## 4. 后台接口清单（实测 21 个）

统一前缀：`https://mms.pinduoduo.com/escort/`
响应格式：`{"errorCode":20000, "errorMsg":"", "result": {...}, "success":true}`

| 接口 | 方法 | 用途 |
|---|---|---|
| **`order/list`** | POST | **订单列表（核心）** |
| `order/summary` | POST | 各状态计数 |
| `order/exception_summary` | POST | 异常订单摘要 |
| `order_exception/list` | POST | 异常订单列表 |
| **`order/check_confirm/normal`** | POST | **提交审核** |
| `mall/list` | GET | 店铺列表（含 `isInventorySync`/`isAutoMerge`） |
| `mall_group/list` | GET | 店铺分组 |
| `warehouse/list` | POST | 仓库列表 |
| `ship_address/list` | GET | 发货地址 |
| `order_flag/list` | GET | 订单标记（颜色标签） |
| `supplier/list` | POST | 供应商列表 |
| `sku_category/list_tree` | POST | 商品类目树 |
| `print_template/ship_template_list` | POST | 面单模板 |
| `print_template/warehouse_template_list` | POST | 仓库打印模板 |
| `cloud_printer/list` | POST | 云打印机 |
| `address_package/list` | POST | 地址包 |
| `user_query_config/list` | POST | 用户查询配置（保存的筛选方案） |
| `janus/api/subSystem/getAuthToken` | POST | 子系统 token（`subSystemId: 22`） |
| `honolulu/order/show_mms_erp` | GET | 是否展示 ERP 入口 |

### 4.1 `order/list` 请求体（完整字段）

```json
{
  "mallIdList": [],                    // 店铺筛选
  "note": "",
  "systemOrPlatformOrderSn": "",       // 订单号（系统/平台）
  "trackingNumber": "",                // 快递单号
  "receiverName": "",
  "recipientInformationType": "default",
  "shippingUserType": "",
  "skuNumberTypeList": [],
  "giftTypes": [],
  "orderType": "",
  "createType": "",
  "shippingIdList": [],
  "printTemplateIdList": [],
  "orderStatus": "WAIT_CHECK",         // ★ 状态：WAIT_CHECK / WAIT_SHIP / SHIPPED ...
  "orderExceptionIdList": [],
  "isNoticePlatformShipped": null,
  "isOrderGoodsRefund": null,
  "isPrintTracking": null,             // 是否打印快递单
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
  "orderBy": "promiseShippingTime-orderId",   // ★ 排序：按承诺发货时间
  "ascOrDesc": "ASC",
  "pageSize": 3000,                    // ★ 支持一次拉 3000 条！
  "page": 1,
  "isSearchSplitGroupSku": true
}
```

**关键发现**：`pageSize: 3000` —— 单次请求即可拉全量，**比现有 JS 滚动采集方案高效得多**。

### 4.2 `order/list` 响应字段（节选）

```json
{
  "orderId": 122694236991,
  "decryptPlatformOrderSn": "261029-214108813741361",   // 平台订单号
  "mallId": 901344969,
  "mallName": "乐品小卖铺",
  "finalStatus": "WAIT_CHECK",
  "confirmTime": "2026-10-29 11:43:29",                 // 付款时间
  "receiverName": "张**",
  "mobile": "1*********9",
  "provinceName": "...", "cityName": "黄冈市", "districtName": "浠水县",
  "goodsAmount": 1318,        // 单位：分
  "orderAmount": 1318,
  "goodsNumber": 1,
  "orderGoodsList": [ ... ],  // 商品明细
  "isPrintTracking": false,
  "isException": false,
  "orderFlagList": [],
  "buyerNote": ""
}
```

> 注：金额字段单位是**分**（1318 = ¥13.18），与现有代码需对齐。

---

## 5. 鉴权与反爬（关键结论）

### 5.1 会话 cookie

必须的关键项（`mms.pinduoduo.com`）：

| Cookie | 作用 |
|---|---|
| `mms_b84d1838` | MMS 会话主标识（本次值：`3616,3693,...` 权限点列表格式） |
| `JSESSIONID` | 后端 session（32 位十六进制） |
| `PASS_ID` | 登录票据 |
| `_nano_fp` | 设备指纹 |

### 5.2 `anti-content` 签名（硬约束）

`escort/order/list` 请求头：

```
anti-content: 0aqWfxUkMwVeQ_jyXaKt_FKccGEYNycj5oPYgO1YTu5oWpNEQJdKVGizttdj4GixntnYt2bBW5E...（约 900 字符）
front-version: 1.1.1
platform: 1
```

**这是拼多多风控的 JS 签名，每次请求动态生成，与页面上下文、时间戳、设备指纹绑定。**

| 方案 | 可行性 |
|---|---|
| 纯 `requests` 直连 | ❌ 被 `anti-content` 拦截 |
| 逆向签名算法 | ⚠️ 可做但极脆弱，风控更新即失效 |
| **Playwright 页面内 `fetch`** | ✅ **推荐**：签名由页面自身 JS 生成 |
| **Playwright DOM 点击** | ✅ 最稳，与真人操作完全一致 |

**结论**：本项目必须坚持「浏览器内执行」，不要尝试纯 HTTP 直连。

### 5.3 `Anti-Content` 生成链路（REA 逆向实证，2026-10-29）

用 [REA](https://rea.tools/zh-CN/)（MCP 逆向工具链）静态分析 `msfeChunk.js` 后确认的完整链路：

```
请求发出前 (beforeSend 插件)
  → isCrawlerInfoRequired(url)          # 按 URL 白名单判断，不是全站
  → getCrawlerInfo() = G()
  → riskSdk.getInstance().getServerTime()
  → new fbeZ({serverTime}).messagePack()   # 真正签名处（RSA）
  → 结果写入 "Anti-Content" 请求头
  → 且 POST 请求会额外塞进 body 的 crawlerInfo 字段
```

**三个关键事实**：

1. **不是所有接口都要签名**。源码里是白名单匹配：
   ```js
   isCrawlerInfoRequired: function(url) {
     return whitelist.some(function(t) { return url.indexOf(t) > -1 })
   }
   ```
2. **POST 请求的 body 会被注入 `crawlerInfo`**：`body = {...JSON.parse(body), crawlerInfo: e}` —— 抓包时容易忽略。
3. **签名失败会降级**：`Anti-Content: getRisckInfoError`（空串兜底），此时请求不报错但数据为空。

**时间戳来源**（SDK 模块 `0JBe`）：
- 端点 `https://api.pinduoduo.com/api/server/_stm`
- 结果缓存在 `window.mmsTime.timeBaseline = {serverTime, localTime}`
- **本地与服务器偏差超过 3 分钟（`18e4` ms）则重新拉取**
- 拿不到时降级为本地 `Date.now()`

> ⚠️ **不要尝试逆向 `fbeZ` 的签名算法**：私钥虽在 bundle 内但被混淆，且版本轮换即失效。页面内 `fetch` 让 SDK 自己签，是唯一稳健解。

---

## 6. 与现有 assistantService 能力的对照

| ERP 能力 | 现有实现 | 状态 |
|---|---|---|
| 全部订单采集 | `pdd-erp-order-all-table.js` | ✅ 已实现（虚拟滚动，较慢） |
| **待审核采集 + 提交** | `pdd-erp-order-audit-goods.js` + `erp_audit.py` | ✅ 已实现 |
| 预售订单 | `pdd-erp-order-presell-list.js` | ✅ 已实现 |
| 已发货查询 | `pdd-erp-order-delivered-query.js` | ✅ 已实现 |
| 待发货打印发货 | `pdd-erp-order-delivering-print-ship.js` | ✅ 已实现 |
| 售后退货物流 | `pdd-after-sale-return-logistics.js` | ✅ 已实现 |
| 库存同步 | `inventory_sync_job.py` | ✅ 已实现 |
| **`escort/order/list` 直连** | 无 | 🆕 **建议新增**（比滚动快 10 倍） |
| **首页待办看板驱动** | 无 | 🆕 建议新增（轻量触发） |
| 采购 / 利润报表 / 快递对账 | 无 | ⬜ 未覆盖 |

---

## 7. 自动化落地建议（按优先级）

### P0：订单采集提速
把 `order/all` 的滚动采集换成 `escort/order/list`（`pageSize: 3000`）：

```python
rows = page.evaluate("""
async () => {
  const r = await fetch('/escort/order/list', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({orderStatus: '', page: 1, pageSize: 3000, orderBy: 'promiseShippingTime-orderId', ascOrDesc: 'ASC', isSearchSplitGroupSku: true}),
  });
  return (await r.json()).result.list;
}
""")
```

> 在页面内 fetch，`anti-content` 由页面拦截器自动附加。**需先在一个真实的 ERP 页面上执行**。

#### 实测数据（2026-10-29，待发货 6382 条）

| 测试 | pageSize | 页数 | 耗时 | 结果 |
|---|---|---|---|---|
| 待审核 | 3000 | 1 | **125 ms** | 3 条 |
| 待发货 | 3000 | 3 | **9.8 s** | 6382 条全量 |
| 待发货 | 10000 | 1 | **5.7 s** | 6382 条全量（一次拉满） |
| 分页正确性 | 1000 | 1/2/3 | — | orderId 首尾不重叠 ✅ |

对比现有 JS 虚拟滚动方案（每步 500ms × 数百步）约十几分钟，**新方案快约 100 倍**。

#### 两个必踩的坑

1. **`orderStatus=""`（全部订单）必须同时传时间段**，否则返回 `51019 请选择时间段`：
   ```python
   payload["createTimeStart"] = "2026-07-01 00:00:00"
   payload["createTimeEnd"]   = "2026-10-29 23:59:59"
   ```
2. **`pageSize` 上限至少 10000**，不用翻页直接一次拉满。

> 金额字段单位是**分**（`orderAmount: 3680` = ¥36.80），接入现有代码时需除以 100 对齐。

### P1：审核流程加固
现有 `pdd-erp-order-audit-goods.js` 的 `DO_AUDIT` 逻辑需确认：
- 勾选必须点 `label` 而非 `input`（否则 viewport 报错）
- 提交后校验 `check_confirm/normal` 返回 + 订单消失 + 计数 -1
- 建议加「白名单店铺 / 金额上限 / 单次条数上限」三重护栏

### P2：待办看板驱动
定时轮询 `POST /escort/order/summary`：
- `waitCheck > 0` → 触发审核
- `即将延迟发货 > 0` → 高优告警
- 避免每次都全量拉单

### P3：售后自动化
`after-sale/manage` 的「同意退款/退货」等按钮可批量化，但**资金相关操作建议保留人工确认**。

---

## 8. 复现步骤

```bash
# 1. 确保拼多多工作台已登录（PddBrowser104）
# 2. 复用其 cookie 打开 ERP
python tmp/probe/erp_explore.py --path /erp/ --name erp_home

# 3. 抓菜单
python tmp/probe/erp_menus2.py

# 4. 抓接口（含 order/list 请求体）
python tmp/probe/erp_api.py
```

**依赖修复记录**：`pdd_desktop_cookies.py` 原有两个缺陷已修复
1. `win32crypt` 缺失时无兜底 → 已加 ctypes DPAPI 实现
2. Chrome 130+ 的 32 字节 host 哈希前缀未剥离 → 已加 `_strip_host_hash()`（**这是登录态一直失效的根因**）

---

## 9. 待确认事项

1. `order/list` 的 `pageSize: 3000` 是否服务端硬上限？更大是否支持？
2. `check_confirm/normal` 是否支持一次提交多单（`orderIdList` 数组）？实测单元素。
3. 审核拆单按钮的下拉选项有哪些（快捷审核/按模板？）
4. 9 家店铺是否都要纳管，还是只做「大鱼精选数码」？
5. 售后「同意退款」是否需要二次人工确认？
