# 如意助手 MCP：智能体安装与使用

这份说明给要接入如意助手的智能体。服务已经在如意助手进程里，不需要再安装浏览器，也不需要登录。

## 1. 先确认服务已经起来

如意助手（桌面程序或 `src/main.py`）启动后，日志里有一行：

```text
[MCP] 局域网 MCP 已启动: http://127.0.0.1:8890/mcp ，http://192.168.x.x:8890/mcp
```

用后面那个局域网地址。`8887` / `8886` 是本机网页，不是 MCP，别的电脑访问不到。

同一局域网才能连。没有 Token。公网地址和路由器端口转发会被拒绝。

默认端口 `8890`。环境变量：`MCP_ENABLED`（默认开）、`MCP_HOST`（默认 `0.0.0.0`）、`MCP_PORT`。

## 2. 安装：把地址写进 MCP 客户端

传输是 Streamable HTTP。只填 URL，不要配 `command`，不要去启动 `playwright_server.py`（那个会另开一个没有登录态的浏览器）。

把 `192.168.x.x` 换成日志里的地址。

### Cursor

写入 `%USERPROFILE%\.cursor\mcp.json`，或项目里的 `.cursor/mcp.json`：

```json
{
  "mcpServers": {
    "ruyi-assistant": {
      "url": "http://192.168.x.x:8890/mcp"
    }
  }
}
```

保存后打开 Cursor 的 MCP 设置，确认 `ruyi-assistant` 已连接。连不上时先看助手是否在运行、两台机器是否在同一局域网、地址是不是 `8890/mcp`。

### 其他客户端

支持远程 MCP / Streamable HTTP 的客户端同样只填这个 URL，请求头留空。

## 3. 使用规则

- 你操作的是如意助手这个应用，不是这台电脑上的其他软件。
- 浏览器工具只控制已经在跑的爬虫浏览器。不要新开 Chrome。
- 调本应用接口只用 `list_app_apis` 和 `call_app_api`。`path` 写成 `/api/...`，不要写 `http://127.0.0.1:8887`。
- 先 `list_app_apis` 确认路径，再 `call_app_api`。不要猜不存在的路径。
- 爬虫和这些工具共用一个浏览器，调用会排队。超时就等上一次结束，不要并行抢页面。
- 返回里 `truncated: true` 表示正文被截断。订单太多时把 `pageSize` 调小再查。

## 4. 工具

| 工具 | 做什么 |
|------|--------|
| `get_usage_guide` | 再读一遍这份说明 |
| `list_app_apis` | 列出本应用全部 `/api/*` 和 `/health` |
| `call_app_api` | 调用其中某一个。参数：`method`、`path`、可选 `query`、`json` |
| `browser_navigate` | 在现有爬虫里打开网址 |
| `browser_snapshot` | 当前网址、标题、可见文本 |
| `browser_screenshot` | 截图 |
| `browser_click` / `browser_fill` / `browser_press` | 点击、输入、按键 |
| `browser_get_text` / `browser_wait_for` | 读文本、等待元素 |
| `browser_evaluate` | 在当前页面执行 JavaScript |
| `browser_request` | 在当前页面里请求同站接口（带登录态） |

`call_app_api` 成功时看 `status` 和 `body`。`ok: false` 时看 `error`，常见是路径没注册，或 `path` 里写了主机名。

## 5. 订单列表

这些都是本应用接口，直接 `call_app_api`：

| 要什么 | method | path |
|--------|--------|------|
| 待发货列表 | POST | `/api/pinduoduo/erp-delivering/pending-list` |
| 待审核列表 | POST | `/api/pinduoduo/erp-audit/pending` |
| 预售订单 | POST | `/api/pinduoduo/erp-presell/collect` |
| 预售记录 | GET | `/api/pinduoduo/erp-order/presell-records` |
| 全部订单同步到飞书 | POST | `/api/pinduoduo/sync-erp-orders` |
| 1688 待收货 | POST | `/api/order_1688/execute` |

示例：取待发货列表。

```json
{
  "method": "POST",
  "path": "/api/pinduoduo/erp-delivering/pending-list",
  "json": {}
}
```

拼多多 ERP 页面自己的 `POST /escort/order/list` 没有 Flask 路由。用现有爬虫页面去调：

1. `browser_navigate`，`url` 为 `https://mms.pinduoduo.com/erp/order/all`
2. `browser_request`：`method` 为 `POST`，`url` 为 `/escort/order/list`，`json` 例如：

```json
{
  "orderStatus": "WAIT_SHIP",
  "page": 1,
  "pageSize": 50,
  "mallIdList": []
}
```

`orderStatus`：`WAIT_CHECK` 待审核，`WAIT_SHIP` 待发货，`SHIPPED` 已发货。`url` 必须是当前页面同站的路径。还没打开拼多多页面就请求，会要求你先 `browser_navigate`。

闲鱼接口走页面里的 `lib.mtop.request`，用 `browser_evaluate`，不要用 `browser_request`。

## 6. Nest 云端（原 nest-cursor）

这些工具已经在同一个 MCP 里，不要再单独启动 `nest-cursor`。它们请求 `https://nestapi.xfysj.top/xcx/api/v1`，用 `NEST_API_DEVICE_KEY` 登录。没配这把密钥时，才用 `NEST_DEVICE_KEY`。

不传 `assistant_key` 时，用本机的 `assistantKey`（生产一般是 `erp-001`）。要操作另一台助手再传入它的 key。

待审核、待发货、打印发货、预售采集会由 Nest 转发回在线助手，再去操作爬虫浏览器，可能要几分钟。这段时间和本机浏览器工具共用一个浏览器，不要并行抢页面。

`pdd_erp_audit_submit` 会真实提交审核。`pdd_erp_delivering_print_ship` 会真实打印并发货。调用前先确认。

| 工具 | 做什么 |
|------|--------|
| `auth_status` | Nest 鉴权是否有效 |
| `list_online_assistants` | 当前连在 Nest 上的助手 |
| `pdd_erp_audit_pending` | 待审核订单 |
| `pdd_erp_audit_submit` | 提交审核，参数 `order_nos` |
| `pdd_erp_audit_today` | 今日已审核 |
| `pdd_erp_today_printed` | 今日已打印，并同步进 Nest |
| `pdd_erp_delivering_pending_list` | 待发货实时列表 |
| `pdd_erp_delivering_print_ship` | 打印并发货 |
| `pdd_erp_presell_collect` | 采集预售订单 |
| `pdd_erp_delivered_records` | 查 Nest 已发货库。日期用 `start_date` / `end_date`（`YYYY-MM-DD`） |

本机页面抓取仍然用第 5 节的 `call_app_api`。要查 Nest 库里的历史快递单，用 `pdd_erp_delivered_records`。

## 7. 不要做的事

- 不要用命令行另起一个 Playwright MCP，也不要再启动 nest-cursor。
- 不要把网页端口当成 MCP。
- 不要给 `call_app_api` 传外链。
- 不要在未打开对应站点时，用 `browser_request` 去访问别的主机。

连上之后，这份说明也会出现在服务器的 instructions、资源 `ruyi://guide` 和工具 `get_usage_guide` 里。
