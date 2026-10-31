# 测试覆盖优先级

## 已完成（P0）

- [x] `notify/dedup.py`
- [x] `notify/filter.py`
- [x] `notify/event.py`
- [x] `tools/feishu/webhook/notify.py`（卡片构建）
- [x] `tools/feishu/contact_lookup.py`（解析 / @ 标签）
- [x] `integrations/nest_client.py`（`extract_chat_text`）
- [x] `ai/banana_client.py`（离线解析，mock HTTP）
- [x] `spider/goofish/item_list.py`（mtop 解析）
- [x] Playwright 集成：闲鱼 DOM、拼多多待发货虚拟列表

## 待补充（P1）

- [ ] `src/config.py` 配置加载与默认值
- [ ] `notify/channels/feishu_webhook.py` 渠道路由
- [ ] `tools/feishu/webhook/qudao_notify.py` 登录加急默认 @

## 手动 / 可选（P2）

- [ ] `src/tools/feishu/test_feishu_table_client.py` → integration + `live_feishu`
- [ ] Flask `test_client` 健康检查路由
